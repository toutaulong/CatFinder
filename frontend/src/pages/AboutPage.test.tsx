// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AboutPage, type BuildInfo } from "./AboutPage";

const BUILD: BuildInfo = {
  version: "0.1.15",
  build: "dev",
  commit: "",
  api_version: "1",
  schema_version: "4",
  licence: "GPL-3.0-or-later",
};

function render(): string {
  return renderToStaticMarkup(
    AboutPage({
      buildInfo: BUILD,
      onViewLicence: () => {},
      onViewNotices: () => {},
      onViewSource: () => {},
    }),
  );
}

describe("AboutPage (I6-ABOUT-01)", () => {
  it("shows the approved identity and independence statement", () => {
    const html = render();
    expect(html).toContain("Copyright © 2026 Artem Kosianchuk");
    expect(html).toContain("Independent project");
    expect(html).toContain("not an official product of any employer or institution");
  });

  it("shows the approved licence, warranty, and content-rights wording", () => {
    const html = render();
    expect(html).toContain("GNU General Public License, version 3 or later");
    expect(html).toContain("provided without warranty");
    expect(html).toContain("does not license downloaded articles or Supporting Information");
  });

  it("offers working licence/notices/source actions", () => {
    const html = render();
    expect(html).toContain("View GNU GPL v3-or-later licence");
    expect(html).toContain("View third-party notices");
    expect(html).toContain("View source (github.com/toutaulong/Catalytica)");
    expect(html).not.toContain("Available after legal artefacts are generated");
  });

  it("uses honest build/commit fallbacks without inventing values", () => {
    const html = renderToStaticMarkup(
      AboutPage({
        buildInfo: { ...BUILD, build: "", commit: "" },
        onViewLicence: () => {},
        onViewNotices: () => {},
      }),
    );
    expect(html).toContain("Development build");
    expect(html).toContain("Not available");
  });
});
