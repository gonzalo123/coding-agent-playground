import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import Markdown from "./Markdown";

const render = (text: string) => renderToStaticMarkup(createElement(Markdown, { text }));

describe("Markdown", () => {
  it("renders bold, lists, code and GFM tables", () => {
    expect(render("**hi**")).toContain("<strong>hi</strong>");
    expect(render("- a\n- b")).toMatch(/<ul[^>]*>\s*<li>a<\/li>\s*<li>b<\/li>\s*<\/ul>/);
    expect(render("```\ncode\n```")).toMatch(/<pre[^>]*><code[^>]*>code\n<\/code><\/pre>/);
    const t = render("| a | b |\n|---|---|\n| 1 | 2 |");
    expect(t).toContain("<table");
    expect(t).toContain("<td");
  });

  it("opens https links safely", () => {
    const h = render("[x](https://example.com)");
    expect(h).toContain('href="https://example.com"');
    expect(h).toContain('target="_blank"');
    expect(h).toContain('rel="noopener noreferrer"');
  });

  it("shows the destination in title for valid links", () => {
    expect(render("[click](https://example.com/a?b=1)")).toContain('title="https://example.com/a?b=1"');
  });

  it.each([
    ["javascript:alert(1)", "javascript:"],
    ["JavaScript:alert(1)", "javascript:"],
    ["&#x6A;avascript:alert(1)", "javascript:"],
    ["vbscript:msgbox(1)", "vbscript:"],
    ["data:text/html,hi", "data:"],
    ["//evil.test", "evil.test"],
    ["/relative", "/relative"],
    [" javascript:alert(1)", "javascript:"],
    ["\tjavascript:alert(1)", "javascript:"],
  ])("blocks link %j as plain text", (url, forbidden) => {
    const h = render(`[x](<${url}>)`);
    expect(h).not.toContain("<a");
    expect(h.toLowerCase()).not.toContain(forbidden);
    expect(h).toContain("<span");
    expect(h).toContain("x");
  });

  it("blocks reference-style images", () => {
    const h = render("![x][r]\n\n[r]: https://evil.test/a.png");
    expect(h).not.toContain("<img");
    expect(h).not.toContain("evil.test");
  });

  it("opens autolinks safely", () => {
    for (const src of ["<https://a.b/?q=1>", "www.example.com"]) {
      const h = render(src);
      expect(h).toContain("<a ");
      expect(h).toContain('target="_blank"');
      expect(h).toContain('rel="noopener noreferrer"');
    }
  });

  it("does not interpret raw HTML", () => {
    const h = render("a <script>alert(1)</script> <b onclick=x>y</b>\n\n<img src=x onerror=alert(1)>");
    expect(h).not.toContain("<script");
    expect(h).not.toContain("<b ");
    expect(h).not.toContain("<img");
    expect(h).not.toContain("onerror");
  });

  it("does not render images", () => {
    const h = render("![alt text](https://evil.test/p.png)");
    expect(h).not.toContain("<img");
    expect(h).not.toContain("evil.test");
    expect(h).toContain("alt text");
  });
});
