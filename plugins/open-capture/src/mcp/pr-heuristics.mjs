const EXCLUDED_DIR_RE =
  /(?:^|\/)(?:fixtures|__fixtures__|__mocks__|__snapshots__|__tests__|tests?|stories|generated|build|dist|node_modules|pods|vendor|coverage|\.next|out)(?:\/|$)/i;

const EXCLUDED_FILE_RE =
  /\.(?:test|spec|story|stories|fixture|fixtures|mock|mocks|gen|generated|min|d)\.[^/]+$/i;

const UI_FILE_PATTERNS = [
  /\.(?:tsx|jsx|css|scss|sass|less|vue|svelte|html|htm|astro|storyboard|xib|xaml)$/i,
  /(?:^|\/)[^/]*(?:View|Screen|Sheet|Dialog|Modal|Button|Card|Banner|Popover|Toolbar|Sidebar)\.swift$/,
  /(?:^|\/)[^/]*(?:Screen|Dialog|Sheet|Button|Activity|Fragment|Composable|View)\.kt$/,
  /(?:^|\/)res\/(?:layout|menu|drawable|anim|animator|color|navigation)[^/]*\/[^/]+\.xml$/i,
  /(?:^|\/)[^/]*_(?:screen|widget|page|view|dialog|sheet)\.dart$/i,
];

const PURE_STYLE_FILE_RE = /\.(?:css|scss|sass|less)$/i;

const NEGATION_RE =
  /\b(?:no\s+(?:ui|visual|user-visible|user-facing|visible)\s+(?:changes?|updates?|impact|diff|differences?)|non-visual|backend[- ]only|internal[- ]only)\b/i;

const UI_KEYWORDS = [
  "ui",
  "ux",
  "screen",
  "sidebar",
  "toolbar",
  "dialog",
  "modal",
  "menu",
  "button",
  "banner",
  "tooltip",
  "popover",
  "animation",
  "transition",
  "typography",
  "dark mode",
  "light mode",
  "responsive layout",
  "responsive",
  "layout",
  "dropdown",
  "navbar",
  "drawer",
  "toast",
  "theme",
  "styling",
  "widget",
  "empty state",
  "loading state",
  "hover",
  "focus ring",
  "carousel",
  "canvas",
];

const PLURALIZABLE_KEYWORDS = new Set([
  "screen",
  "sidebar",
  "toolbar",
  "dialog",
  "modal",
  "menu",
  "button",
  "banner",
  "tooltip",
  "popover",
  "animation",
  "transition",
  "responsive layout",
  "layout",
  "dropdown",
  "navbar",
  "drawer",
  "toast",
  "theme",
  "widget",
  "empty state",
  "loading state",
  "focus ring",
  "carousel",
]);

const INTERACTIVE_KEYWORDS = new Set([
  "animation",
  "transition",
  "dialog",
  "modal",
  "menu",
  "dropdown",
  "drawer",
  "popover",
  "tooltip",
  "toast",
  "hover",
  "carousel",
  "loading state",
  "button",
  "sidebar",
  "toolbar",
]);

const EXTRA_INTERACTIVE_TERMS_RE =
  /\b(?:drag|drop|scroll|toggle|interactive|workflow|onboarding|wizard|navigation|click|shortcut|keyboard|filter|search|sort|submit|form|animate|keyframe)\b/i;

const DIFF_INTERACTIVE_RE =
  /\b(?:onClick|onSubmit|onChange|onKeyDown|onPointerDown|addEventListener|useState|useTransition|@keyframes|transition:|animation:)\b/;

const EXISTING_MEDIA_PATTERNS = [
  /!\[[^\]]*\]\([^)\s]+(?:\s+"[^"]*")?\)/i,
  /\[[^\]]*\]\(\/uploads\/[0-9a-fA-F]{16,64}\/[^)\s]+\.(?:mp4|webm|mov|gif|png|jpe?g|webp)(?:\?[^)\s]*)?(?:\s+"[^"]*")?\)/i,
  /<img\b[^>]*\bsrc\s*=\s*["'][^"']+["']/i,
  /<video\b/i,
  /https?:\/\/github\.com\/user-attachments\/assets\/[A-Za-z0-9-]+/i,
  /https?:\/\/user-images\.githubusercontent\.com\/[^\s)"'>]+/i,
  /https?:\/\/[^\s)"'>]+\.(?:mp4|webm|mov|gif|png|jpe?g|webp)(?:\?[^\s)"'>]*)?(?=$|[\s)"'>])/i,
];

function normalizePath(filePath) {
  return String(filePath || "")
    .trim()
    .replace(/\\/g, "/")
    .replace(/^\.\//, "");
}

function isExcludedPath(filePath) {
  return EXCLUDED_DIR_RE.test(filePath) || EXCLUDED_FILE_RE.test(filePath);
}

function isUiFilePath(filePath) {
  if (!filePath || isExcludedPath(filePath)) {
    return false;
  }
  return UI_FILE_PATTERNS.some((pattern) => pattern.test(filePath));
}

function extractFilesFromDiff(diffText) {
  if (!diffText || typeof diffText !== "string") {
    return [];
  }
  const files = new Set();
  const lines = diffText.split(/\r?\n/);

  let active = false;
  let candidate = null;
  let deleted = false;
  let inHunk = false;

  function flush() {
    if (active && !deleted && candidate) {
      const normalized = normalizePath(candidate);
      if (normalized) {
        files.add(normalized);
      }
    }
    active = false;
    candidate = null;
    deleted = false;
    inHunk = false;
  }

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];

    if (/^diff --git\s+/.test(line)) {
      flush();
      active = true;
      const gitPrefixed = line.match(/^diff --git a\/.+ b\/(.+)$/);
      if (gitPrefixed) {
        candidate = gitPrefixed[1];
      } else {
        const gitNoPrefix = line.match(/^diff --git (\S+)\s+(\S+)$/);
        if (gitNoPrefix) {
          candidate = gitNoPrefix[2];
        }
      }
      continue;
    }

    if (!inHunk) {
      if (/^deleted file mode\b/.test(line)) {
        deleted = true;
        candidate = null;
        continue;
      }

      const renameMatch = line.match(/^rename to (.+)$/);
      if (renameMatch) {
        active = true;
        candidate = renameMatch[1].trim();
        continue;
      }

      if (/^---\s+/.test(line)) {
        if (!active) {
          active = true;
        }
        continue;
      }

      const plusMatch = line.match(/^\+\+\+\s+(.+)$/);
      if (plusMatch) {
        active = true;
        const rawTarget = plusMatch[1].split("\t")[0].trim();
        if (rawTarget === "/dev/null" || rawTarget === "b/dev/null") {
          deleted = true;
          candidate = null;
        } else {
          candidate = rawTarget.startsWith("b/") ? rawTarget.slice(2) : rawTarget;
        }
        continue;
      }

      if (/^@@\s/.test(line)) {
        inHunk = true;
      }
      continue;
    }

    // Inside a hunk: detect the start of a new file in plain patches without `diff --git`
    if (/^---\s+\S/.test(line) && i + 1 < lines.length && /^\+\+\+\s+\S/.test(lines[i + 1])) {
      flush();
      active = true;
    }
  }

  flush();
  return [...files];
}

function escapeRegExp(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function findMatchedKeywords(text) {
  const matched = [];
  for (const keyword of UI_KEYWORDS) {
    const suffix = PLURALIZABLE_KEYWORDS.has(keyword) ? "s?" : "";
    const re = new RegExp(`\\b${escapeRegExp(keyword)}${suffix}\\b`, "i");
    if (re.test(text)) {
      matched.push(keyword);
    }
  }
  return matched;
}

function stripHtmlComments(text) {
  return text.replace(/<!--[\s\S]*?-->/g, " ");
}

function stripFencedCodeBlocks(text) {
  return text.replace(/```[\s\S]*?```/g, " ").replace(/~~~[\s\S]*?~~~/g, " ");
}

function stripUncheckedTaskListLines(text) {
  return text.replace(/^\s*[-*+]\s*\[\s\]\s*.*$/gm, " ");
}

function sanitizeBodyForTextHeuristics(body) {
  return stripUncheckedTaskListLines(stripFencedCodeBlocks(stripHtmlComments(body)));
}

function stripNonRenderedMarkdown(body) {
  return stripFencedCodeBlocks(stripHtmlComments(body)).replace(/`[^`\r\n]*`/g, " ");
}

function detectExistingMedia(body) {
  if (!body || typeof body !== "string") {
    return false;
  }
  const visibleBody = stripNonRenderedMarkdown(body);
  return EXISTING_MEDIA_PATTERNS.some((re) => re.test(visibleBody));
}

/**
 * Determine the recommended PR capture action from classification results and local preference.
 *
 * @param {object} [params]
 * @param {"visual" | "non_visual"} params.eligibility
 * @param {boolean} params.hasExistingMedia
 * @param {number} params.confidence
 * @param {string[]} [params.matchedFiles]
 * @param {"ask" | "always" | "never" | null | undefined} [params.autoCapture]
 * @returns {"none" | "offer" | "auto_draft"}
 */
export function computeRecommendedPrAction({
  eligibility,
  hasExistingMedia,
  confidence,
  matchedFiles = [],
  autoCapture,
} = {}) {
  if (autoCapture === "never" || eligibility !== "visual" || hasExistingMedia === true) {
    return "none";
  }
  if (autoCapture === "always") {
    const fileCount = Array.isArray(matchedFiles) ? matchedFiles.length : 0;
    if (fileCount > 0 || (typeof confidence === "number" && confidence >= 0.75)) {
      return "auto_draft";
    }
    return "offer";
  }
  return "offer";
}

/**
 * Clean-room classifier to assess whether a pull request has user-visible UI changes
 * worth capturing as a video demo or annotated screenshot.
 *
 * @param {object} [input]
 * @param {string} [input.title]
 * @param {string} [input.body]
 * @param {string[]} [input.changedFiles]
 * @param {string} [input.diffText]
 * @param {"ask" | "always" | "never" | null | undefined} [input.autoCapture]
 * @returns {{
 *   eligibility: "visual" | "non_visual",
 *   confidence: number,
 *   reasons: string[],
 *   matched_files: string[],
 *   has_existing_media: boolean,
 *   suggested_format: "video" | "screenshot" | "none",
 *   auto_capture?: "ask" | "always" | "never" | null,
 *   recommended_action: "none" | "offer" | "auto_draft"
 * }}
 */
export function assessPrVisualChange({
  title = "",
  body = "",
  changedFiles = [],
  diffText = "",
  autoCapture = undefined,
} = {}) {
  const normalizedTitle = String(title || "");
  const normalizedBody = String(body || "");
  const visibleBody = sanitizeBodyForTextHeuristics(normalizedBody);
  const combinedText = `${normalizedTitle}\n${visibleBody}`.trim();

  const rawFiles = Array.isArray(changedFiles) ? changedFiles.map(normalizePath).filter(Boolean) : [];
  const filesToInspect = rawFiles.length > 0 ? rawFiles : extractFilesFromDiff(diffText);
  const uniqueFiles = [...new Set(filesToInspect)];

  const matchedFiles = uniqueFiles.filter(isUiFilePath);
  const excludedCount = uniqueFiles.filter((f) => isExcludedPath(f)).length;
  const matchedKeywords = combinedText ? findMatchedKeywords(combinedText) : [];
  const hasNegation = combinedText ? NEGATION_RE.test(combinedText) : false;
  const hasExistingMedia = detectExistingMedia(visibleBody);

  const buildResult = ({ eligibility, confidence, reasons, matched_files, suggested_format }) => {
    const roundedConfidence = Number(confidence.toFixed(2));
    const recommendedAction = computeRecommendedPrAction({
      eligibility,
      hasExistingMedia,
      confidence: roundedConfidence,
      matchedFiles: matched_files,
      autoCapture,
    });
    const out = {
      eligibility,
      confidence: roundedConfidence,
      reasons,
      matched_files,
      has_existing_media: hasExistingMedia,
      suggested_format,
    };
    if (autoCapture !== undefined) {
      out.auto_capture = autoCapture ?? null;
    }
    out.recommended_action = recommendedAction;
    return out;
  };

  const reasons = [];

  if (hasExistingMedia) {
    reasons.push("PR description already includes embedded image or video media.");
  }

  if (hasNegation) {
    reasons.push("PR title or body explicitly indicates no user-visible UI changes.");
    return buildResult({
      eligibility: "non_visual",
      confidence: 0.92,
      reasons,
      matched_files: matchedFiles,
      suggested_format: "none",
    });
  }

  if (matchedFiles.length > 0) {
    reasons.push(
      `Matched ${matchedFiles.length} UI source file${matchedFiles.length === 1 ? "" : "s"} (${matchedFiles
        .slice(0, 5)
        .join(", ")}${matchedFiles.length > 5 ? ", ..." : ""}).`
    );
  } else if (uniqueFiles.length > 0 && excludedCount > 0) {
    reasons.push(
      `Ignored ${excludedCount} excluded path${excludedCount === 1 ? "" : "s"} (tests, stories, fixtures, generated, or build output).`
    );
  }

  if (matchedKeywords.length > 0) {
    reasons.push(`Detected UI terminology in PR text: ${matchedKeywords.slice(0, 6).join(", ")}.`);
  }

  const isVisual = matchedFiles.length > 0 || matchedKeywords.length > 0;

  if (!isVisual) {
    reasons.push("No UI source files or visual change keywords detected.");
    return buildResult({
      eligibility: "non_visual",
      confidence: uniqueFiles.length > 0 ? 0.85 : 0.6,
      reasons,
      matched_files: [],
      suggested_format: "none",
    });
  }

  let confidence;
  if (matchedFiles.length > 0 && matchedKeywords.length > 0) {
    confidence = matchedFiles.length >= 2 ? 0.95 : 0.9;
  } else if (matchedFiles.length > 0) {
    confidence = matchedFiles.length >= 2 ? 0.85 : 0.78;
  } else {
    confidence = matchedKeywords.length >= 2 ? 0.68 : 0.56;
  }

  const hasInteractiveKeyword =
    matchedKeywords.some((kw) => INTERACTIVE_KEYWORDS.has(kw)) ||
    EXTRA_INTERACTIVE_TERMS_RE.test(combinedText);
  const hasInteractiveDiff = Boolean(diffText && DIFF_INTERACTIVE_RE.test(diffText));
  const onlyStyleFiles =
    matchedFiles.length > 0 && matchedFiles.every((file) => PURE_STYLE_FILE_RE.test(file));

  let suggestedFormat;
  if (hasInteractiveKeyword || hasInteractiveDiff) {
    suggestedFormat = "video";
  } else if (onlyStyleFiles) {
    suggestedFormat = "screenshot";
  } else if (matchedFiles.length >= 2) {
    suggestedFormat = "video";
  } else {
    suggestedFormat = "screenshot";
  }

  return buildResult({
    eligibility: "visual",
    confidence,
    reasons,
    matched_files: matchedFiles,
    suggested_format: suggestedFormat,
  });
}
