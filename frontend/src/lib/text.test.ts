import { describe, expect, it } from "vitest";
import { actionText, plainMessage, runStatus, startedAt, strategyName } from "./text";

describe("plainMessage", () => {
  it("drops the emoji the server puts in front", () => {
    expect(plainMessage("🎉 It costs £45.17.")).toBe("It costs £45.17.");
    expect(plainMessage("⚠️ The page has no phone number.")).toBe("The page has no phone number.");
    expect(plainMessage("❌ Step 2 failed")).toBe("Step 2 failed");
  });

  it("keeps everything else, including emoji inside the text", () => {
    expect(plainMessage("5 stars ⭐ from readers")).toBe("5 stars ⭐ from readers");
    expect(plainMessage("")).toBe("");
  });
});

describe("actionText", () => {
  it("says what a recorded action did in plain words", () => {
    expect(actionText('{"action":"navigate","selector":null,"value":"https://a.test"}')).toBe("Opened https://a.test");
    expect(actionText('{"action":"type","selector":"#q","value":"laptop"}')).toBe("Typed “laptop”");
    expect(actionText('{"action":"extract","selector":null,"value":"[]"}')).toBe("Read the page");
    expect(actionText('{"action":"click","selector":"e15","value":null}')).toBe("Clicked e15");
    expect(actionText('{"action":"computer","selector":null,"value":"Open Spotify"}')).toBe("Open Spotify");
  });

  it("falls back to the raw text for anything it does not know", () => {
    expect(actionText('{"action":"dismiss_popup"}')).toBe("dismiss popup");
    expect(actionText("not json")).toBe("not json");
    expect(actionText(null)).toBe("");
  });
});

describe("runStatus", () => {
  it("names each recorded status and how it went", () => {
    expect(runStatus("success")).toEqual({ label: "Done", tone: "good" });
    expect(runStatus("partial")).toEqual({ label: "Partly done", tone: "warn" });
    expect(runStatus("failed")).toEqual({ label: "Failed", tone: "bad" });
    expect(runStatus("failure")).toEqual({ label: "Failed", tone: "bad" });
    expect(runStatus("cancelled")).toEqual({ label: "Stopped", tone: "idle" });
    expect(runStatus("running")).toEqual({ label: "Running", tone: "live" });
  });

  it("shows an unknown status as it is", () => {
    expect(runStatus("queued")).toEqual({ label: "queued", tone: "idle" });
  });
});

describe("strategyName", () => {
  it("shows a readable name for every strategy, and unknown ones as they are", () => {
    expect(strategyName("plan_then_execute")).toBe("Plan, then execute");
    expect(strategyName("desktop_app")).toBe("desktop app");
  });
});

describe("startedAt", () => {
  it("reads the server's time, which has no zone, as UTC", () => {
    expect(startedAt("2026-12-23T14:44:23.094656")?.toISOString()).toBe("2026-12-23T14:44:23.094Z");
    expect(startedAt("2026-12-23T14:44:23+00:00")?.toISOString()).toBe("2026-12-23T14:44:23.000Z");
  });

  it("gives nothing for a missing or broken time", () => {
    expect(startedAt(null)).toBeNull();
    expect(startedAt("soon")).toBeNull();
  });
});
