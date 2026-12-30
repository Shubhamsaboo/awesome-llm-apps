import os

from dotenv import load_dotenv
from evoagentx.actions.code_extraction import CodeExtraction
from evoagentx.actions.code_verification import CodeVerification
from evoagentx.agents import AgentManager
from evoagentx.core.module_utils import extract_code_blocks
from evoagentx.models import LiteLLM, LiteLLMConfig, OpenAILLM, OpenAILLMConfig
from evoagentx.workflow import WorkFlow, WorkFlowGenerator, WorkFlowGraph

load_dotenv()

DEFAULT_OPENAI_MODEL = "gpt-6-luna"
DEFAULT_ANTHROPIC_MODEL = "anthropic/claude-sonnet-5-6"

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
OPENAI_MODEL = (os.getenv("OPENAI_MODEL") or "").strip() or DEFAULT_OPENAI_MODEL
ANTHROPIC_MODEL = (os.getenv("ANTHROPIC_MODEL") or "").strip() or DEFAULT_ANTHROPIC_MODEL
if "/" not in ANTHROPIC_MODEL:
    ANTHROPIC_MODEL = f"anthropic/{ANTHROPIC_MODEL}"


def main():
    openai_config = OpenAILLMConfig(
        model=OPENAI_MODEL,
        openai_key=OPENAI_API_KEY,
        stream=True,
        output_response=True,
        max_completion_tokens=16000,
    )
    llm = OpenAILLM(config=openai_config)

    goal = "Generate html code for the Tetris game that can be played in the browser."
    target_directory = "examples/output/tetris_game"

    wf_generator = WorkFlowGenerator(llm=llm)
    workflow_graph: WorkFlowGraph = wf_generator.generate_workflow(goal=goal)
    workflow_graph.display()

    agent_manager = AgentManager()
    agent_manager.add_agents_from_workflow(workflow_graph, llm_config=openai_config)

    workflow = WorkFlow(graph=workflow_graph, agent_manager=agent_manager, llm=llm)
    output = workflow.execute()

    # Verify and repair the generated code with Claude
    verification_llm_config = LiteLLMConfig(
        model=ANTHROPIC_MODEL,
        anthropic_key=ANTHROPIC_API_KEY,
        stream=True,
        output_response=True,
        max_tokens=64000,
    )
    verification_llm = LiteLLM(config=verification_llm_config)

    code_verifier = CodeVerification()
    output = code_verifier.execute(
        llm=verification_llm,
        inputs={"requirements": goal, "code": output},
    ).verified_code

    os.makedirs(target_directory, exist_ok=True)
    code_blocks = extract_code_blocks(output)
    if len(code_blocks) == 1:
        file_path = os.path.join(target_directory, "index.html")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(code_blocks[0])
        print(f"You can open this HTML file in a browser to play the Tetris game: {file_path}")
        return

    code_extractor = CodeExtraction()
    results = code_extractor.execute(
        llm=llm,
        inputs={"code_string": output, "target_directory": target_directory},
    )

    print(f"Extracted {len(results.extracted_files)} files:")
    for filename, path in results.extracted_files.items():
        print(f"  - {filename}: {path}")

    if results.main_file:
        print(f"\nMain file: {results.main_file}")
        file_type = os.path.splitext(results.main_file)[1].lower()
        if file_type == ".html":
            print("You can open this HTML file in a browser to play the Tetris game")
        else:
            print("This is the main entry point for your application")


if __name__ == "__main__":
    main()
