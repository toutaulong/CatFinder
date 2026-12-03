// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Schemas } from "../api/client";
import { openExternal, pickFolder } from "../lib/open";
import { Button } from "../components/ui";

const GITHUB_URL = "https://github.com/toutaulong/CatFinder";
const REGISTER_URLS: Record<"openalex" | "core" | "springer", string> = {
  openalex: "https://openalex.org/signup",
  core: "https://core.ac.uk/services/api#form",
  springer: "https://dev.springernature.com/products/open-access/",
};

export interface IntroductionPageProps {
  version: string;
  onDone: () => void;
}

export function IntroductionPage({ version, onDone }: IntroductionPageProps) {
  const [settings, setSettings] = useState<Schemas["SettingsResponse"] | null>(null);
  const [email, setEmail] = useState("");
  const [openalex, setOpenalex] = useState("");
  const [core, setCore] = useState("");
  const [springer, setSpringer] = useState("");
  const [outputRoot, setOutputRoot] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [credentialsSaved, setCredentialsSaved] = useState(false);

  useEffect(() => {
    api
      .getSettings()
      .then((s) => {
        setSettings(s);
        setOutputRoot(s.output_root ?? "");
      })
      .catch(() => undefined);
  }, []);

  async function saveCredentials() {
    setError(null);
    setCredentialsSaved(false);
    const patch: Schemas["SettingsPatch"] = {};
    if (email.trim()) patch.contact_email = email.trim();
    if (openalex.trim()) patch.openalex_api_key = openalex.trim();
    if (core.trim()) patch.core_api_key = core.trim();
    if (springer.trim()) patch.springer_nature_api_key = springer.trim();
    try {
      await api.patchSettings(patch);
      setCredentialsSaved(true);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function chooseFolder() {
    setError(null);
    const path = await pickFolder();
    if (!path) return;
    setOutputRoot(path);
    try {
      await api.patchSettings({ output_root: path });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  return (
    <div className="space-y-5">
      <p className="text-center text-lg text-body">
        A free software tool that makes discovering, retrieving, and scoring Open-Access
        scientific articles effortless.
      </p>

      <div className="flex justify-center">
        <span className="rounded bg-brand px-3 py-1 text-surface">[ v{version} ]</span>
      </div>

      <div className="flex justify-center">
        <button
          className="text-body underline underline-offset-4 hover:text-white"
          onClick={() => void openExternal(GITHUB_URL)}
        >
          Meet us on GitHub
        </button>
      </div>

      <div className="mx-auto w-[90%] border-t border-dashed border-rule" />

      <div>
        <span className="rounded bg-brand px-3 py-1 text-surface">Quick start in five steps</span>
      </div>

      <p className="text-body">
        1) Paste in your personal email and API keys—if you don’t have them yet, the buttons
        below will help.
      </p>

      <div className="space-y-3">
        <CredentialField
          label="Email"
          value={email}
          onChange={setEmail}
          type="email"
          configured={settings?.configured}
          emptyLabel="not configured"
        />
        <CredentialField
          label="OpenAlex API"
          value={openalex}
          onChange={setOpenalex}
          register={REGISTER_URLS.openalex}
          configured={settings?.credentials_configured.openalex_api_key}
        />
        <CredentialField
          label="Core API"
          value={core}
          onChange={setCore}
          register={REGISTER_URLS.core}
          configured={settings?.credentials_configured.core_api_key}
        />
        <CredentialField
          label="Springer nature API"
          value={springer}
          onChange={setSpringer}
          register={REGISTER_URLS.springer}
          configured={settings?.credentials_configured.springer_nature_api_key}
        />
        <div>
          <Button onClick={() => void saveCredentials()}>
            {credentialsSaved ? "Saved" : "Save credentials"}
          </Button>
        </div>
      </div>

      <p className="text-muted">
        APIs are essential for CatFinder to work correctly—so we highly recommend setting them
        up. Registering and using all of them is free. Your API keys are stored only on your
        device (in your application data folder), and you can change or delete them anytime in
        Settings.
      </p>

      <p className="text-body">2) Set an output folder - all downloads will be stored there:</p>

      <div className="flex justify-center">
        <button
          className="w-full max-w-md rounded border border-rule bg-panel px-2 py-1.5 text-left text-sm text-body"
          onClick={() => void chooseFolder()}
          aria-label="Choose output folder"
        >
          {outputRoot || "Choose folder…"}
        </button>
      </div>

      <p className="text-muted">
        You can also leave this field blank—a default folder will be used instead.
      </p>

      <p className="text-body">3) Set up your search in four simple steps:</p>
      <ol className="list-decimal space-y-2 pl-6 text-body">
        <li>Create a new Config and give it a name.</li>
        <li>
          Enter the keywords you’re interested in (e.g., photocatalysis) and the number of
          articles to download—leave the number blank if you want all matching articles.
        </li>
        <li>
          Optionally, adjust the extra settings—though it’s best to leave them as they are unless
          you have a clear reason to change them.
        </li>
        <li>Save your Config using the green button in the upper-right corner.</li>
      </ol>

      <p className="text-body">
        4) Run your first search: Click Start run and wait until all articles have been
        retrieved. The estimated time is provided for reference only. You can minimize the
        window while downloading.
      </p>

      <p className="text-body">
        5) Once the run finishes, you can view the results in the corresponding window. Open the
        output folder—all structured data is stored in folders named by DOI. Your downloaded
        materials are ready to use!
      </p>

      {error ? <p className="text-danger">{error}</p> : null}

      <div>
        <Button onClick={onDone}>Continue</Button>
      </div>
    </div>
  );
}

function CredentialField({
  label,
  value,
  onChange,
  register,
  type = "password",
  configured,
  emptyLabel = "not set",
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  register?: string;
  type?: string;
  configured?: boolean;
  emptyLabel?: string;
}) {
  return (
    <label className="block text-sm">
      <span className="text-gold-text">{label}</span>
      {configured !== undefined ? (
        <span className="ml-2 text-xs text-body">{configured ? "configured" : emptyLabel}</span>
      ) : null}
      <input
        className="mt-1 block w-full rounded border border-functional-gold bg-panel px-2 py-1.5 text-body"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        autoComplete="off"
        type={type}
        aria-label={label}
        placeholder={
          configured ? "•••••••• (unchanged)" : type === "email" ? "Enter your email" : "enter key"
        }
      />
      {register ? (
        <button
          className="mt-1 text-xs text-info underline underline-offset-2"
          onClick={() => void openExternal(register)}
        >
          register API
        </button>
      ) : null}
    </label>
  );
}

