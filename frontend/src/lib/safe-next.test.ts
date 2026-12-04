import { test } from "node:test";
import assert from "node:assert/strict";
import { safeNext } from "./safe-next.ts";

test("accepte les chemins internes", () => {
  assert.equal(safeNext("/dashboard"), "/dashboard");
  assert.equal(safeNext("/courses/12?tab=quiz#a"), "/courses/12?tab=quiz#a");
  assert.equal(safeNext("/"), "/");
});

test("refuse tout ce qui peut sortir du site", () => {
  const bad = [
    undefined,
    null,
    "",
    "dashboard",
    "//evil.com",
    "/\\evil.com",
    "\\\\evil.com",
    "/\t/evil.com",
    "/\n/evil.com",
    "/\r/evil.com",
    "/ /evil.com",
    "https://evil.com",
    "javascript:alert(1)",
    "http:evil.com",
    "/\\/evil.com",
    "/a\\b",
  ];
  for (const b of bad) assert.equal(safeNext(b), "/dashboard", JSON.stringify(b));
});

test("valeur de repli personnalisable", () => {
  assert.equal(safeNext("//x", "/home"), "/home");
});
