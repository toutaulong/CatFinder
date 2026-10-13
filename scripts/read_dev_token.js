#!/usr/bin/env node
// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

// Read a CatFinder port.json and print the port and bearer token.

'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');

function runtimeDir() {
  if (process.env.CATFINDER_RUNTIME_DIR) {
    return process.env.CATFINDER_RUNTIME_DIR;
  }
  if (process.platform === 'win32') {
    return path.join(
      process.env.APPDATA || path.join(os.homedir(), 'AppData', 'Roaming'),
      'CatFinder',
      'runtime'
    );
  }
  const base = process.env.XDG_DATA_HOME || path.join(os.homedir(), '.local', 'share');
  return path.join(base, 'CatFinder', 'runtime');
}

function readPortJson(filePath) {
  const target = filePath || path.join(runtimeDir(), 'port.json');
  const raw = fs.readFileSync(target, 'utf8');
  const data = JSON.parse(raw);
  if (typeof data.port !== 'number' || typeof data.token !== 'string') {
    throw new Error(`invalid port.json at ${target}: expected {port, token}`);
  }
  return {
    port: data.port,
    token: data.token,
    startedAt: data.started_at,
    running: Boolean(data.running),
  };
}

function main(argv) {
  const filePath = argv[2];
  try {
    const info = readPortJson(filePath);
    process.stdout.write(`port=${info.port}\ntoken=${info.token}\n`);
    return 0;
  } catch (err) {
    process.stderr.write(`read_dev_token: ${err.message}\n`);
    return 1;
  }
}

if (require.main === module) {
  process.exitCode = main(process.argv);
}

module.exports = { readPortJson, runtimeDir };
