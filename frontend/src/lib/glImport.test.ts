import { describe, expect, it } from "vitest";

import { GL_IMPORT_AUTO_START_MAX_BYTES, shouldAutoStartGlImport } from "./glImport";

describe("glImport size guard", () => {
  it("auto starts for files up to 5MB", () => {
    expect(shouldAutoStartGlImport(GL_IMPORT_AUTO_START_MAX_BYTES)).toBe(true);
  });

  it("does not auto start for larger files", () => {
    expect(shouldAutoStartGlImport(GL_IMPORT_AUTO_START_MAX_BYTES + 1)).toBe(false);
  });
});

