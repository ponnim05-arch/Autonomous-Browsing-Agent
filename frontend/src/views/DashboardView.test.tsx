import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { DashboardView } from "./DashboardView";

describe("DashboardView without data", () => {
  // The server render is the state before any metrics have arrived
  const html = renderToStaticMarkup(<DashboardView />);

  it("shows no invented figures", () => {
    for (const figure of ["91.2%", "16.8s", ">840<", ">0.4<", "89.5%", "94%", "plan-then-execute", "self-reflective"]) {
      expect(html).not.toContain(figure);
    }
  });

  it("says it is still loading", () => {
    expect(html).toContain("Loading metrics");
  });
});
