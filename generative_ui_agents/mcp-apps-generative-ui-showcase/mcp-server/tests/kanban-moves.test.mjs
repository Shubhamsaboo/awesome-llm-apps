import assert from 'node:assert/strict';
import { test } from 'node:test';
import { addCard, createBoard, moveCard } from '../src/kanban.ts';

function setup() {
  const board = createBoard('Work');
  const [source, target] = board.columns;
  const add = (column, title) => addCard(board.id, column.id, {title, priority:'medium',tags:[]}).card;
  const moving = add(source, 'moving');
  add(target, 'first');
  add(target, 'last');
  return {board, source, target, moving};
}

test('invalid positions cannot remove or reorder a card', () => {
  for (const position of [-1, 1.5, NaN, Infinity, -Infinity]) {
    const {board, target, moving} = setup();
    const before = structuredClone(board);
    assert.equal(moveCard(board.id, moving.id, target.id, position).success, false);
    assert.deepEqual(board, before);
  }
});

test('valid positions and positions beyond the end preserve ordering', () => {
  for (const [position, expected] of [[0,['moving','first','last']], [1,['first','moving','last']], [99,['first','last','moving']], [undefined,['first','last','moving']]]) {
    const {board, source, target, moving} = setup();
    assert.equal(moveCard(board.id, moving.id, target.id, position).success, true);
    assert.deepEqual(source.cards, []);
    assert.deepEqual(target.cards.map(c=>c.title), expected);
  }
});

test('moving within one column retains every card exactly once', () => {
  const {board, target} = setup();
  const last = target.cards[1];
  assert.equal(moveCard(board.id, last.id, target.id, 0).success, true);
  assert.deepEqual(target.cards.map(c=>c.title), ['last','first']);
  assert.equal(new Set(target.cards.map(c=>c.id)).size, 2);
});
