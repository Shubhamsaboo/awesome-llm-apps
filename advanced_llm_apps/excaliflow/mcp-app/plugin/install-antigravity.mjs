#!/usr/bin/env node
/**
 * One-command portable installer for the ExcaliFlow Antigravity MCP App plugin,
 * plus a config printer for Claude Desktop, Cursor, and other MCP Apps hosts.
 *
 * Usage:
 *   node plugin/install-antigravity.mjs                  # Build + install into ~/.gemini/config/plugins/excaliflow
 *   node plugin/install-antigravity.mjs --print-config   # Build (if needed) + print generic mcpServers JSON
 *   node plugin/install-antigravity.mjs --uninstall      # Remove the installed Antigravity plugin
 *   node plugin/install-antigravity.mjs --plugin-dir=... # Install to a custom plugins directory
 */
import fs from 'fs';
import os from 'os';
import path from 'path';
import { execFileSync } from 'child_process';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const mcpAppDir = path.resolve(__dirname, '..');
const serverPath = path.resolve(mcpAppDir, 'server.mjs');
const buildScriptPath = path.resolve(mcpAppDir, 'build-app.mjs');
const distHtmlPath = path.resolve(mcpAppDir, 'dist', 'excaliflow-mcp-app.html');
const nodeModulesPath = path.resolve(mcpAppDir, 'node_modules');
const pluginJsonSrc = path.resolve(__dirname, 'plugin.json');
const logoSvgSrc = path.resolve(__dirname, 'assets', 'logo.svg');

const args = process.argv.slice(2);
const isPrintConfig = args.includes('--print-config');
const isUninstall = args.includes('--uninstall');
const isSkipBuild = args.includes('--skip-build');

function resolvePluginsRoot() {
  for (const arg of args) {
    if (arg.startsWith('--plugin-dir=')) {
      const raw = arg.slice('--plugin-dir='.length).trim();
      if (!raw) {
        console.error('Error: --plugin-dir= cannot be empty.');
        process.exit(1);
      }
      return path.resolve(raw);
    }
  }
  const envDir = String(process.env.ANTIGRAVITY_PLUGINS_DIR || '').trim();
  if (envDir) {
    return path.resolve(envDir);
  }
  return path.join(os.homedir(), '.gemini', 'config', 'plugins');
}

function assertPrerequisites() {
  const major = Number(process.versions.node.split('.')[0] || 0);
  if (major < 18) {
    console.error(`ExcaliFlow MCP App requires Node.js 18+ (found ${process.version}).`);
    process.exit(1);
  }
  if (!fs.existsSync(nodeModulesPath)) {
    console.error('Dependencies are not installed yet.');
    console.error(`Run "npm install" inside ${mcpAppDir} first, then re-run this command.`);
    process.exit(1);
  }
}

function ensureBuilt() {
  if (isSkipBuild && fs.existsSync(distHtmlPath)) return;
  const sources = [
    path.resolve(mcpAppDir, '..', 'index.html'),
    path.resolve(mcpAppDir, 'mcp-bridge.mjs'),
    path.resolve(mcpAppDir, 'assets', 'Excalifont-Regular.woff2'),
    buildScriptPath
  ];
  let needsBuild = !fs.existsSync(distHtmlPath);
  if (!needsBuild) {
    const distMtime = fs.statSync(distHtmlPath).mtimeMs;
    for (const src of sources) {
      if (fs.existsSync(src) && fs.statSync(src).mtimeMs > distMtime) {
        needsBuild = true;
        break;
      }
    }
  }
  if (needsBuild) {
    console.log('Building single-file ExcaliFlow MCP App bundle...');
    execFileSync(process.execPath, [buildScriptPath], {
      cwd: mcpAppDir,
      stdio: 'inherit'
    });
  }
}

function printGenericConfig() {
  assertPrerequisites();
  ensureBuilt();
  const config = {
    mcpServers: {
      excaliflow: {
        command: process.execPath,
        args: [serverPath]
      }
    }
  };
  console.log('\nMerge the "excaliflow" entry into the "mcpServers" object in your MCP Apps host config');
  console.log('(e.g. claude_desktop_config.json or .vscode/mcp.json), or paste the whole block if empty:\n');
  console.log(JSON.stringify(config, null, 2));
  console.log('\nNote: Keep this cloned folder in place — the config runs mcp-app/server.mjs from here.\n');
}

function uninstallPlugin() {
  const targetDir = path.join(resolvePluginsRoot(), 'excaliflow');
  const repoExcaliflowDir = path.resolve(mcpAppDir, '..');
  if (path.resolve(targetDir) === repoExcaliflowDir) {
    console.error(`Refusing to uninstall: target matches the source repository (${repoExcaliflowDir}).`);
    process.exit(1);
  }
  if (!fs.existsSync(targetDir)) {
    console.log(`ExcaliFlow plugin is not installed at ${targetDir}.`);
    return;
  }
  const manifestPath = path.join(targetDir, 'plugin.json');
  if (!fs.existsSync(manifestPath)) {
    console.error(`Refusing to remove ${targetDir}: plugin.json not found (not a valid ExcaliFlow plugin directory).`);
    process.exit(1);
  }
  fs.rmSync(targetDir, { recursive: true, force: true });
  console.log(`Removed ExcaliFlow plugin from ${targetDir}.`);
  console.log('Your saved diagrams in Antigravity plugin data were left untouched.');
}

function installPlugin() {
  assertPrerequisites();
  ensureBuilt();

  const pluginsRoot = resolvePluginsRoot();
  const targetDir = path.join(pluginsRoot, 'excaliflow');
  const assetsDir = path.join(targetDir, 'assets');
  const wasAlreadyInstalled = fs.existsSync(path.join(targetDir, 'plugin.json'));

  fs.mkdirSync(assetsDir, { recursive: true });
  fs.copyFileSync(pluginJsonSrc, path.join(targetDir, 'plugin.json'));
  fs.copyFileSync(logoSvgSrc, path.join(assetsDir, 'logo.svg'));

  // Remove any legacy bash wrapper from earlier installs so the plugin dir stays clean
  const legacyBinDir = path.join(targetDir, 'bin');
  if (fs.existsSync(legacyBinDir)) {
    fs.rmSync(legacyBinDir, { recursive: true, force: true });
  }

  // Invoke process.execPath directly so nvm/fnm/Volta/Homebrew Node and Windows all work reliably
  const mcpConfig = {
    mcpServers: {
      excaliflow: {
        command: process.execPath,
        args: [serverPath, '--data_dir=${PLUGIN_DATA}']
      }
    }
  };
  fs.writeFileSync(
    path.join(targetDir, 'mcp_config.json'),
    JSON.stringify(mcpConfig, null, 2) + '\n',
    'utf8'
  );

  console.log(`\nInstalled ExcaliFlow Antigravity plugin at:\n  ${targetDir}`);
  console.log(`Using Node runtime:\n  ${process.execPath}`);
  console.log(`Pointing to MCP server:\n  ${serverPath}`);
  console.log('\nNote: Keep this cloned folder in place — the plugin runs mcp-app/server.mjs from it.');
  console.log('If you move the repo later, just re-run "npm run install-antigravity".\n');
  if (wasAlreadyInstalled) {
    console.log('Next step:');
    console.log('  Restart the "excaliflow_excaliflow" server from Antigravity MCP Servers settings to pick up changes.\n');
  } else {
    console.log('Next steps:');
    console.log('  1. Antigravity auto-discovers plugins in ~/.gemini/config/plugins/ (no restart required).');
    console.log('  2. Try asking: "Draw an animated RAG pipeline in ExcaliFlow and pulse a query from User."');
    console.log('  3. Or open ExcaliFlow from the side pane "+" menu or left sidebar.\n');
  }
}

if (isPrintConfig) {
  printGenericConfig();
} else if (isUninstall) {
  uninstallPlugin();
} else {
  installPlugin();
}
