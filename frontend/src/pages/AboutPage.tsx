// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

export interface BuildInfo {
  version: string;
  build: string;
  commit: string;
  api_version: string;
  schema_version: string;
  licence: string;
}

export interface AboutPageProps {
  buildInfo: BuildInfo;
  onViewLicence?: () => void;
  onViewNotices?: () => void;
  onViewSource?: () => void;
}

export function AboutPage({
  buildInfo,
  onViewLicence,
  onViewNotices,
  onViewSource,
}: AboutPageProps) {
  return (
    <section className="space-y-4">
      <div>
        <h1 className="text-xl font-bold text-body">CatFinder</h1>
        <p className="text-sm text-body">Copyright © 2026 Artem Kosianchuk</p>
        <p className="text-sm text-body">
          Independent project. CatFinder is not an official product of any employer or
          institution.
        </p>
      </div>

      <div className="rounded border border-rule bg-panel p-4 text-sm text-body">
        <dl className="space-y-1">
          <div className="flex justify-between">
            <dt className="text-gold-text">Version</dt>
            <dd>{buildInfo.version}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-gold-text">Build</dt>
            <dd>{buildInfo.build || "Development build"}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-gold-text">Commit</dt>
            <dd>{buildInfo.commit || "Not available"}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-gold-text">API version</dt>
            <dd>{buildInfo.api_version}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-gold-text">Schema version</dt>
            <dd>{buildInfo.schema_version}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-gold-text">Licence</dt>
            <dd>{buildInfo.licence}</dd>
          </div>
        </dl>
      </div>

      <div className="rounded border border-rule bg-panel p-4 text-sm text-body">
        <p>
          CatFinder is free software and may be redistributed and/or modified under the GNU
          General Public License, version 3 or later.
        </p>
        <p className="mt-2">
          CatFinder is provided without warranty, to the extent permitted by law, including
          without any implied warranty of merchantability or fitness for a particular purpose.
        </p>
        <p className="mt-2">
          The CatFinder program licence does not license downloaded articles or Supporting
          Information. Those files remain under their original terms. Public access does not by
          itself grant permission to redistribute them.
        </p>
      </div>

      <div className="rounded border border-rule bg-panel p-4 text-sm text-body">
        <p className="mb-2">Legal documents</p>
        <div className="space-y-1">
          <button
            type="button"
            className="block w-full rounded border border-functional-gold px-2 py-1 text-left text-gold-text"
            onClick={onViewLicence}
          >
            View GNU GPL v3-or-later licence
          </button>
          <button
            type="button"
            className="block w-full rounded border border-functional-gold px-2 py-1 text-left text-gold-text"
            onClick={onViewNotices}
          >
            View third-party notices
          </button>
          <button
            type="button"
            className="block w-full rounded border border-functional-gold px-2 py-1 text-left text-gold-text"
            onClick={onViewSource}
          >
            View source (github.com/toutaulong/Catalytica)
          </button>
        </div>
      </div>
    </section>
  );
}

