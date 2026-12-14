import { describe, it, expect } from "vitest";
import { toSpeechText } from "../speechText";
import { micErrorMessage } from "../speechRecognition";

describe("voice helpers", () => {
  it("strips markdown and code blocks", () => {
    const spoken = toSpeechText("Hello **world**\n```python\nprint(1)\n```");
    expect(spoken).toContain("Hello world");
    expect(spoken).toContain("Here is the code.");
  });

  it("truncates long text", () => {
    const long = "a ".repeat(600);
    const spoken = toSpeechText(long);
    expect(spoken.length).toBeLessThanOrEqual(950);
    expect(spoken).toContain("The rest is on your screen.");
  });

  it("maps permission error", () => {
    expect(micErrorMessage("not-allowed")).toMatch(/permission/i);
  });

  it("maps no-speech error", () => {
    expect(micErrorMessage("no-speech")).toMatch(/did not hear/i);
  });

  it("maps unsupported browser", () => {
    expect(micErrorMessage("unknown-code")).toMatch(/did not work/i);
  });
});