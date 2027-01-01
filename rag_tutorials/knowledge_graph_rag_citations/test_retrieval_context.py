from itertools import combinations
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

import knowledge_graph_rag as app


def entity(name, source):
    return {"name": name, "source": source, "description": f"Evidence for {name}",
            "chunk": f"Original passage about {name}", "type": "CONCEPT"}


def test_isolated_retrieval_hit_is_available_as_citable_context(monkeypatch):
    seed = entity("Standalone concept", "standalone.txt")
    graph = SimpleNamespace(semantic_search=Mock(return_value=[seed]),
                            find_related_entities=Mock(return_value=[]))
    chat = Mock(return_value={"message": {"content": "The concept is documented [1]."}})
    monkeypatch.setattr(app.ollama_client, "chat", chat)
    result = app.generate_answer_with_citations("What is the concept?", graph)
    prompt = chat.call_args.kwargs["messages"][0]["content"]
    assert "[1] Standalone concept: Evidence for Standalone concept" in prompt
    assert len(result.citations) == 1
    assert result.citations[0].source_document == "standalone.txt"
    assert result.citations[0].source_text == seed["chunk"]


def test_seeds_and_shared_neighbors_each_get_one_source_number(monkeypatch):
    first, second, neighbor = entity("First", "one.txt"), entity("Second", "two.txt"), entity("Neighbor", "three.txt")
    graph = SimpleNamespace(semantic_search=Mock(return_value=[first, second]),
                            find_related_entities=Mock(side_effect=[[neighbor, first], [neighbor]]))
    chat = Mock(return_value={"message": {"content": "Evidence [1], [2], and [3]."}})
    monkeypatch.setattr(app.ollama_client, "chat", chat)
    result = app.generate_answer_with_citations("question", graph)
    prompt = chat.call_args.kwargs["messages"][0]["content"]
    for name in ("First", "Second", "Neighbor"):
        assert prompt.count(f": Evidence for {name}") == 1
    assert {citation.source_document for citation in result.citations} == {"one.txt", "two.txt", "three.txt"}


def test_same_name_in_different_source_documents_remains_distinct(monkeypatch):
    seeds = [entity("Shared name", "one.txt"), entity("Shared name", "two.txt")]
    graph = SimpleNamespace(semantic_search=Mock(return_value=seeds),
                            find_related_entities=Mock(return_value=[]))
    monkeypatch.setattr(app.ollama_client, "chat", Mock(
        return_value={"message": {"content": "First source [1], second source [2]."}}))
    result = app.generate_answer_with_citations("question", graph)
    assert {citation.source_document for citation in result.citations} == {"one.txt", "two.txt"}


def test_no_retrieval_hits_does_not_call_the_model(monkeypatch):
    graph = SimpleNamespace(semantic_search=Mock(return_value=[]))
    chat = Mock()
    monkeypatch.setattr(app.ollama_client, "chat", chat)
    result = app.generate_answer_with_citations("question", graph)
    assert result.citations == []
    assert "couldn't find" in result.answer
    chat.assert_not_called()


def hit(name, description, source="doc.txt"):
    return {**entity(name, source), "description": description}


def search(monkeypatch, question, entities):
    """Search a graph that holds these entities in this order. Return the names that were found."""
    def run(query, terms, names):
        assert "LIMIT" not in query, "the ranking has to see every match"
        assert "e.name IN $names" in query
        return [found for found in entities
                if found["name"] in names or any(term.lower() in f"{found['name']} {found['description']}".lower() for term in terms)]

    monkeypatch.setattr(app, "GraphDatabase", MagicMock())
    graph = app.KnowledgeGraphManager("bolt://unused", "user", "password")
    graph.driver.session.return_value.__enter__.return_value.run = run
    return graph.semantic_search(question)


def names(entities):
    return [found["name"] for found in entities]


GRAPH = [
    hit("WHO", "World Health Organization, a United Nations agency"),
    hit("CAN", "Controller Area Network, a vehicle network"),
    hit("GraphRAG", "Combines knowledge graphs with retrieval"),
    hit("Jane Smith", "The scientist who founded DataSense and can explain it"),
    hit("DataSense", "Analyzes business data"),
    hit("Sales", "The part of the business that talks to customers"),
]


# The answer starts from the first three names.
@pytest.mark.parametrize("question, expected", [
    ("When was WHO founded?", ["WHO", "Jane Smith"]),
    ("CAN bus", ["CAN", "DataSense", "Sales"]),
    # Without the capitals, other matches come first, but WHO and CAN are still found.
    ("when was who founded?", ["Jane Smith", "WHO"]),
    ("What is a can bus?", ["DataSense", "Sales", "CAN"]),
    ("Who developed GraphRAG?", ["GraphRAG", "WHO", "Jane Smith"]),
    ("WHAT IS GRAPHRAG?", ["GraphRAG"]),
    ("How is Jane Smith related to DataSense?", ["Jane Smith", "DataSense"]),
    ("What are the main topics?", ["CAN", "Jane Smith", "Sales"]),
])
def test_ranking_does_not_depend_on_the_order_in_the_database(monkeypatch, question, expected):
    for i in range(len(GRAPH)):
        order = GRAPH[i:] + GRAPH[:i]
        assert names(search(monkeypatch, question, order))[:3] == expected
        assert names(search(monkeypatch, question, order[::-1]))[:3] == expected


@pytest.mark.parametrize("step", [1, -1])
@pytest.mark.parametrize("name, question", [
    ("GraphRAG", "What are the key concepts in GraphRAG and who developed it?"),
    ("GraphRAG", "What is Graph RAG?"),
    ("Knowledge Graph", "What are knowledge graphs?"),
    ("Jane Smith", "Who is Jane?"),
    ("Jane Smith", "Which key concepts did Jane develop?"),
    ("Will Smith", "What did Will build?"),
    ("PostgreSQL", "What is postgres?"),
    ("C++ compiler", "C++"),
    ("京都大学", "京都"),
])
def test_entity_comes_before_entities_that_only_mention_it(monkeypatch, step, name, question):
    others = [hit(f"Concept {i:02}", f"One of the key concepts that were developed for {name}") for i in range(12)]
    found = search(monkeypatch, question, [*others, hit(name, "Short description")][::step])
    assert names(found) == [name, *(f"Concept {i:02}" for i in range(9))]


@pytest.mark.parametrize("question, expected", [
    ("What are the key concepts in GraphRAG?", ["GraphRAG", "Key Terms and Concepts", "AI"]),
    # "AI" is only a part of "explain".
    ("Explain the key terms", ["Key Terms and Concepts", "AI", "GraphRAG"]),
])
def test_entity_named_in_the_question_comes_first(monkeypatch, question, expected):
    entities = [hit("AI", "The field"), hit("GraphRAG", "The technique"), hit("Key Terms and Concepts", "The first chapter")]
    assert names(search(monkeypatch, question, entities)) == expected


@pytest.mark.parametrize("question, expected", [
    ("Where does the bus go?", "Shuttle"),
    ("Which team handles PR?", "Media Desk"),
    ("Who should manage PR?", "Media Desk"),
])
def test_part_of_a_word_in_a_name_does_not_count_as_the_name(monkeypatch, question, expected):
    entities = [hit("Business Plan", "A document"), hit("Product Roadmap", "A list"),
                hit("Shuttle", "A bus to the airport"), hit("Media Desk", "The team that handles PR, managed by Ann")]
    assert names(search(monkeypatch, question, entities))[0] == expected


def test_equal_matches_are_sorted_by_name(monkeypatch):
    words = ["planet", "river", "tower", "garden", "bridge"]
    # Each description has two of the words and the plural of the other three.
    entities = [hit(f"Text {i}", " ".join(word if word in pair else f"{word}s" for word in words))
                for i, pair in enumerate(combinations(words, 2))]
    found = search(monkeypatch, "Which planet, river, tower, garden and bridge?", entities[::-1])
    assert found == entities


def test_plural_of_a_name_counts_as_the_name(monkeypatch):
    entities = [hit("Chatbot", "Built on LLMs"), hit("LLM", "LLMs predict the next word")]
    assert names(search(monkeypatch, "What are LLMs?", entities)) == ["LLM", "Chatbot"]


def test_whole_words_count_more_than_parts_of_words(monkeypatch):
    shuttle = hit("Shuttle", "A bus to the airport")
    assert names(search(monkeypatch, "Where does the bus go?", [*GRAPH, shuttle]))[:3] == ["Shuttle", "DataSense", "Sales"]


def test_acronym_in_a_description_counts_as_a_keyword(monkeypatch):
    entities = [hit("Recommendation Engine", "Ranks films"), hit("World Health Organization", "WHO for short")]
    assert names(search(monkeypatch, "What does the WHO recommend?", entities))[0] == "World Health Organization"


@pytest.mark.parametrize("question, expected", [("What is AI?", ["AI"]), ("Is IT fair?", ["IT"]), ("Who made it?", [])])
def test_short_name_is_found_as_a_whole_word(monkeypatch, question, expected):
    entities = [hit("Retail Chain", "Sells shoes"), hit("AI", "Machines that learn"), hit("IT", "The computer team")]
    assert names(search(monkeypatch, question, entities)) == expected


def test_first_three_names_are_different(monkeypatch):
    entities = [hit(name, "A person", f"{i}.txt") for i in range(2) for name in ("Ann", "Bob", "Cid", "Dan")]
    assert names(search(monkeypatch, "Do Ann, Bob, Cid and Dan agree?", entities))[:4] == ["Ann", "Bob", "Cid", "Ann"]


@pytest.mark.parametrize("name, question, expected", [
    ("Alex", "Is Alex in Berlin?", [("Alex", "one.txt"), ("Alex", "two.txt"), ("Berlin", "three.txt")]),
    # Too short for a keyword, but named in the question.
    ("EU", "Is the EU in Berlin?", [("EU", "one.txt"), ("EU", "two.txt"), ("Berlin", "three.txt")]),
    # The other Alex only matches "the".
    ("Alex", "Who is the engineer in Berlin?", [("Alex", "one.txt"), ("Berlin", "three.txt")]),
])
def test_every_matching_document_with_the_name_is_a_starting_point_once(monkeypatch, name, question, expected):
    hits = [hit(name, "An engineer", "one.txt"), entity("Berlin", "three.txt"), hit(name, "The cook", "two.txt")]
    related = Mock(side_effect=lambda name, source, hops: [entity(f"Employer in {source}", source)])
    graph = SimpleNamespace(semantic_search=Mock(return_value=hits), find_related_entities=related)
    chat = Mock(return_value={"message": {"content": ""}})
    monkeypatch.setattr(app.ollama_client, "chat", chat)
    app.generate_answer_with_citations(question, graph)
    prompt = chat.call_args.kwargs["messages"][0]["content"]
    assert [call.args for call in related.call_args_list] == expected
    assert all(f"Employer in {source}" in prompt for _, source in expected)


def test_name_in_many_documents_leaves_room_for_other_names_and_keeps_every_passage(monkeypatch):
    question = "How is Jane Smith related to DataSense?"
    passages = [{**found, "source": f"{i}.txt", "chunk": f"{found['name']} in {i}.txt"} for i in range(3) for found in GRAPH[3:5]]
    found = search(monkeypatch, question, passages)
    assert names(found)[:2] == ["Jane Smith", "DataSense"]
    assert found == search(monkeypatch, question, passages[::-1])

    graph = SimpleNamespace(semantic_search=Mock(return_value=found), find_related_entities=Mock(return_value=[]))
    answer = {"message": {"content": "".join(f"[{i}]" for i in range(1, 7))}}
    monkeypatch.setattr(app.ollama_client, "chat", Mock(return_value=answer))
    citations = app.generate_answer_with_citations(question, graph).citations
    assert sorted(citation.source_text for citation in citations) == sorted(passage["chunk"] for passage in passages)
