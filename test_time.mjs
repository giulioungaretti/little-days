import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

const html = readFileSync(new URL("./planner.template.html", import.meta.url), "utf8");
const source = html.match(/<script id="time-format">([\s\S]*?)<\/script>/)?.[1];
assert.ok(source, "The standalone planner must include its time formatter");
const context = {};
runInNewContext(source, context);

test("noon and midnight stay unambiguous in 24-hour notation", () => {
  for (const value of ["00:00", "12:00", "13:00", "23:59"]) {
    assert.equal(context.normalizeTime(value), value);
    assert.equal(context.validTime(value), true);
  }
});

test("numeric-keyboard entries normalise without requiring a colon key", () => {
  for (const [input, expected] of [
    ["0", "00:00"], ["9", "09:00"], ["09", "09:00"],
    ["930", "09:30"], ["0930", "09:30"], ["1330", "13:30"],
    ["9:30", "09:30"], [" 13:30 ", "13:30"],
  ]) {
    assert.equal(context.normalizeTime(input), expected, input);
  }
});

test("invalid hours, minutes, partial input and AM/PM never become saved times", () => {
  for (const value of ["", "24", "24:00", "1260", "09:99", "99:00", "12:3", "12:", "-1", "12 PM", "12am"]) {
    assert.equal(context.normalizeTime(value), null, value);
    assert.equal(context.validTime(value), false, value);
  }
});
