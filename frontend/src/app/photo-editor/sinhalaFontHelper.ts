/**
 * Standalone Sinhala Font & Style helper for the isolated Photo Editor Studio.
 * Mirrors the exact FM-Abhaya Wijesekara conversion and Video Editor typography presets
 * without importing or modifying any Video Creator files.
 */

export interface StudioFontEntry {
  family: string;
  ass_family?: string;
  subfamily?: string;
  label: string;
  filename: string;
  style_tag?: string;
  encoding?: string;
  supported_codepoints?: number[];
  recommended_style?: {
    font_size: number;
    font_thickness: number;
    font_brightness: number;
    outline_width: number;
    shadow_depth: number;
    bold_text: boolean;
    profile_tag?: string;
  };
  sample_si?: string;
  url?: string;
  regular_url?: string;
  bold_url?: string;
  added_at?: number;
  is_new?: boolean;
  source?: string;
}

export interface SinhalaStylePresetSpec {
  id: string;
  label: string;
  color: string;
  outline_width: number;
  shadow_depth: number;
  font_thickness: number;
  font_brightness: number;
  bold: boolean;
  italic: boolean;
  badgeColor: string;
}

export const VIDEO_EDITOR_STYLE_PRESETS: SinhalaStylePresetSpec[] = [
  {
    id: "rw_aesthetic",
    label: "RW Aesthetic",
    color: "#FFFFFF",
    outline_width: 1.2,
    shadow_depth: 2.8,
    font_thickness: 0.0,
    font_brightness: 1.1,
    bold: true,
    italic: false,
    badgeColor: "from-zinc-100 to-zinc-400",
  },
  {
    id: "soft_fade",
    label: "Soft Calligraphy",
    color: "#FFFBEB",
    outline_width: 0.8,
    shadow_depth: 3.4,
    font_thickness: 0.0,
    font_brightness: 1.2,
    bold: false,
    italic: false,
    badgeColor: "from-amber-100 to-amber-300",
  },
  {
    id: "tiktok_yellow",
    label: "TikTok Yellow",
    color: "#FACC15",
    outline_width: 2.8,
    shadow_depth: 3.2,
    font_thickness: 0.2,
    font_brightness: 1.05,
    bold: true,
    italic: false,
    badgeColor: "from-yellow-300 to-amber-500",
  },
  {
    id: "capcut_pop",
    label: "CapCut Bold Pop",
    color: "#FFFFFF",
    outline_width: 3.4,
    shadow_depth: 3.5,
    font_thickness: 0.5,
    font_brightness: 1.0,
    bold: true,
    italic: false,
    badgeColor: "from-white to-sky-300",
  },
  {
    id: "neon_cyan",
    label: "Neon Cyan Glow",
    color: "#22D3EE",
    outline_width: 1.4,
    shadow_depth: 3.0,
    font_thickness: 0.0,
    font_brightness: 1.45,
    bold: true,
    italic: false,
    badgeColor: "from-cyan-300 to-sky-500",
  },
];

const FM_VOWELS: Record<string, string> = {
  "\u0d85": "w",
  "\u0d86": "wd",
  "\u0d87": "we",
  "\u0d88": "wE",
  "\u0d89": "b",
  "\u0d8a": "B",
  "\u0d8b": "W",
  "\u0d8c": "W+",
  "\u0d8d": "R",
  "\u0d8e": "RR",
  "\u0d8f": ",",
  "\u0d90": ",=",
  "\u0d91": "t",
  "\u0d92": "ta",
  "\u0d93": "ft",
  "\u0d94": "T",
  "\u0d95": "Ta",
  "\u0d96": "TD",
};

const FM_CONSONANTS: Record<string, string> = {
  "\u0d9a": "l",
  "\u0d9b": "L",
  "\u0d9c": ".",
  "\u0d9d": ">",
  "\u0d9e": "*",
  "\u0d9f": "\u00d5",
  "\u0da0": "p",
  "\u0da1": "P",
  "\u0da2": "c",
  "\u0da3": "J",
  "\u0da4": "[",
  "\u0da5": "{",
  "\u0da6": "C",
  "\u0da7": "g",
  "\u0da8": "G",
  "\u0da9": "v",
  "\u0daa": "V",
  "\u0dab": "K",
  "\u0dac": "~",
  "\u0dad": ";",
  "\u0dae": "F",
  "\u0daf": "o",
  "\u0db0": "O",
  "\u0db1": "k",
  "\u0db3": "|",
  "\u0db4": "m",
  "\u0db5": "M",
  "\u0db6": "n",
  "\u0db7": "N",
  "\u0db8": "u",
  "\u0db9": "U",
  "\u0dba": "h",
  "\u0dbb": "r",
  "\u0dbd": ",",
  "\u0dc0": "j",
  "\u0dc1": "Y",
  "\u0dc2": "I",
  "\u0dc3": "i",
  "\u0dc4": "y",
  "\u0dc5": "<",
  "\u0dc6": "f*",
};

const FM_VOWEL_SIGNS = new Set([
  "\u0dcf", "\u0dd0", "\u0dd1", "\u0dd2", "\u0dd3",
  "\u0dd4", "\u0dd6", "\u0dd8", "\u0df2", "\u0dd9",
  "\u0dda", "\u0ddb", "\u0ddc", "\u0ddd", "\u0dde",
]);

const FM_CURVED_PAAPILLA_CONSONANTS = new Set([
  "\u0d9a", "\u0d9c", "\u0d9d", "\u0d9f", "\u0dad",
  "\u0db1", "\u0db7", "\u0dc1", "\u0dc3", "\u0dc4", "\u0dc6",
]);

const FM_HALANT_LIGATURES: Record<string, number> = {
  "\u0d9b": 0xc4, "\u0da0": 0xc9, "\u0da1": 0xfd, "\u0da2": 0xca,
  "\u0da7": 0xdc, "\u0da9": 0xe2, "\u0dac": 0xe5, "\u0db0": 0xe8,
  "\u0db6": 0xec, "\u0db8": 0xef, "\u0db9": 0xf2, "\u0dbb": 0xbe,
  "\u0dc0": 0xf5,
};

const FM_PRECOMPOSED_LIGATURES: Record<string, number> = {
  "\u0d9b\u0dd2": 0xc5, "\u0da0\u0dd2": 0xd1, "\u0da1\u0dd2": 0xfe, "\u0da2\u0dd2": 0xf0,
  "\u0da7\u0dd2": 0xe1, "\u0da8\u0dd2": 0xc0, "\u0da9\u0dd2": 0xe4, "\u0daa\u0dd2": 0xce,
  "\u0daf\u0dd2": 0xc8, "\u0db0\u0dd2": 0xea, "\u0db6\u0dd2": 0xed, "\u0db8\u0dd2": 0xf1,
  "\u0db9\u0dd2": 0xf4, "\u0dbb\u0dd2": 0xdf, "\u0dc0\u0dd2": 0xfa,
  "\u0d9b\u0dd3": 0xc7, "\u0da0\u0dd3": 0xd6, "\u0da1\u0dd3": 0xc2, "\u0da2\u0dd3": 0xd4,
  "\u0da7\u0dd3": 0xe0, "\u0da8\u0dd3": 0xc1, "\u0da9\u0dd3": 0xe3, "\u0daa\u0dd3": 0xd0,
  "\u0daf\u0dd3": 0xa7, "\u0db0\u0dd3": 0xeb, "\u0db6\u0dd3": 0xee, "\u0db8\u0dd3": 0xf3,
  "\u0db9\u0dd3": 0xf6, "\u0dbb\u0dd3": 0xcd, "\u0dc0\u0dd3": 0xf9,
  "\u0daf\u0dd4": 0xff, "\u0daf\u0dd6": 0xa5, "\u0db3\u0dd4": 0xf7, "\u0db3\u0dd6": 0xaa,
  "\u0dbb\u0dd4": 0x2f, "\u0dbb\u0dd6": 0x3f, "\u0dc5\u0dd4": 0xa8, "\u0dc5\u0dd6": 0xc6,
};

export function unicodeToWijesekaraFm(text: string, supportedCodepoints?: number[]): string {
  if (!text || !/[\u0d80-\u0dff]/.test(text)) return text;
  const cpSet =
    supportedCodepoints && supportedCodepoints.length > 0
      ? new Set(supportedCodepoints)
      : null;
  const has = (cp: number) => cpSet === null || cpSet.has(cp);

  const out: string[] = [];
  let i = 0;
  const n = text.length;
  while (i < n) {
    let ch = text[i];
    if (ch in FM_VOWELS) {
      out.push(FM_VOWELS[ch]);
      i += 1;
      continue;
    }
    if (ch === "\u0d82") {
      out.push("x");
      i += 1;
      continue;
    }
    if (ch === "\u0d83") {
      out.push("#");
      i += 1;
      continue;
    }
    if (ch === "\u0df4") {
      out.push(".");
      i += 1;
      continue;
    }
    if (ch in FM_CONSONANTS) {
      let repha = false;
      if (
        ch === "\u0dbb" &&
        i + 3 < n &&
        text[i + 1] === "\u0dca" &&
        text[i + 2] === "\u200d" &&
        text[i + 3] in FM_CONSONANTS
      ) {
        repha = true;
        i += 3;
        ch = text[i];
      }
      let base = FM_CONSONANTS[ch];
      if (base === "\u00d5" && !has(0xd5)) base = ".";
      else if (base === "~" && !has(0x7e)) base = "v";

      let isKsha = false;
      if (
        ch === "\u0d9a" &&
        i + 3 < n &&
        text[i + 1] === "\u0dca" &&
        text[i + 2] === "\u200d" &&
        text[i + 3] === "\u0dc2" &&
        has(0xcb)
      ) {
        base = "\u00cb";
        isKsha = true;
        i += 3;
      }

      let medial = "";
      if (i + 3 < n && text[i + 1] === "\u0dca" && text[i + 2] === "\u200d") {
        const nxt = text[i + 3];
        if (nxt === "\u0dba") {
          medial = "H";
          i += 3;
        } else if (nxt === "\u0dbb") {
          medial = "%";
          i += 3;
        }
      }

      const sign = i + 1 < n ? text[i + 1] : "";
      const rephaMark = repha ? "`" : "";
      const useCurvedU = (isKsha || FM_CURVED_PAAPILLA_CONSONANTS.has(ch)) && medial === "";

      if (sign === "\u0dca") {
        if (!isKsha && medial !== "H" && ch in FM_HALANT_LIGATURES && has(FM_HALANT_LIGATURES[ch])) {
          out.push(String.fromCharCode(FM_HALANT_LIGATURES[ch]) + medial + rephaMark);
        } else {
          out.push(base + medial + "a" + rephaMark);
        }
        i += 2;
        continue;
      }
      if (!FM_VOWEL_SIGNS.has(sign)) {
        out.push(base + medial + rephaMark);
        i += 1;
        continue;
      }

      const ligKey = ch + sign;
      if (!isKsha && medial !== "H" && ligKey in FM_PRECOMPOSED_LIGATURES) {
        if (medial === "" || sign === "\u0dd2" || sign === "\u0dd3") {
          const ligCp = FM_PRECOMPOSED_LIGATURES[ligKey];
          if (has(ligCp)) {
            out.push(String.fromCharCode(ligCp) + medial + rephaMark);
            i += 2;
            continue;
          }
        }
        if (medial === "" && ligKey === "\u0db3\u0dd4" && has(0x5c)) {
          out.push("\\" + rephaMark);
          i += 2;
          continue;
        }
        if (medial === "" && ligKey === "\u0daf\u0dd4" && has(0xf8)) {
          out.push(String.fromCharCode(0xf8) + rephaMark);
          i += 2;
          continue;
        }
      }

      if (sign === "\u0dcf") out.push(base + medial + rephaMark + "d");
      else if (sign === "\u0dd0") out.push(base + medial + rephaMark + "e");
      else if (sign === "\u0dd1") out.push(base + medial + rephaMark + "E");
      else if (sign === "\u0dd2") out.push(base + medial + "s" + rephaMark);
      else if (sign === "\u0dd3") out.push(base + medial + "S" + rephaMark);
      else if (sign === "\u0dd4") out.push(base + medial + (useCurvedU ? "=" : "q") + rephaMark);
      else if (sign === "\u0dd6") out.push(base + medial + (useCurvedU ? "+" : "Q") + rephaMark);
      else if (sign === "\u0dd8") out.push(base + medial + rephaMark + "D");
      else if (sign === "\u0df2") out.push(base + medial + rephaMark + "DD");
      else if (sign === "\u0dd9") out.push("f" + base + medial + rephaMark);
      else if (sign === "\u0dda") {
        if (!isKsha && medial !== "H" && ch in FM_HALANT_LIGATURES && has(FM_HALANT_LIGATURES[ch])) {
          out.push("f" + String.fromCharCode(FM_HALANT_LIGATURES[ch]) + medial + rephaMark);
        } else {
          out.push("f" + base + medial + "a" + rephaMark);
        }
      } else if (sign === "\u0ddb") out.push("ff" + base + medial + rephaMark);
      else if (sign === "\u0ddc") out.push("f" + base + medial + rephaMark + "d");
      else if (sign === "\u0ddd") out.push("f" + base + medial + rephaMark + "da");
      else if (sign === "\u0dde") out.push("f" + base + medial + rephaMark + "D");
      i += 2;
      continue;
    }
    if (ch !== "\u200d" && ch !== "\u200c") out.push(ch);
    i += 1;
  }
  return out.join("");
}

export interface StyledTextSegment {
  text: string;
  kind: "sinhala" | "punct" | "emoji";
}

const EMOJI_SPLIT_RE =
  /((?:[\uD83C][\uDDE6-\uDDFF]){2}|[#*0-9]\uFE0F?\u20E3|(?:[\uD83C-\uDBFF][\uDC00-\uDFFF]|[\u2600-\u27BF\u2300-\u23FF\u2B00-\u2BFF])(?:[\uFE0F\u200D]|[\uD83C][\uDFFB-\uDFFF]|[\uD83C-\uDBFF][\uDC00-\uDFFF]|[\u2600-\u27BF])*)/g;

const SINHALA_RUN_RE = /([\u0D80-\u0DFF\u200C\u200D]+(?:\s+[\u0D80-\u0DFF\u200C\u200D]+)*)/g;

/**
 * Segment Sinhala text for live browser preview so:
 * - Emojis render in native color emoji font without `-webkit-text-stroke` muddying them
 * - Dots (`...`, `…`), punctuation, digits & Latin inside FM Wijesekara / ISI fonts render
 *   with a clean serif/sans fallback instead of turning `.` into Sinhala `ග`!
 */
export function segmentSinhalaForPreview(
  text: string,
  font?: StudioFontEntry | null
): StyledTextSegment[] {
  if (!text) return [];
  const isLegacyFm = font?.encoding === "wijesekara_fm" || font?.encoding === "isi";
  const out: StyledTextSegment[] = [];

  // 1. Split out emojis first
  let lastEmj = 0;
  EMOJI_SPLIT_RE.lastIndex = 0;
  let em: RegExpExecArray | null;
  const rough: { text: string; isEmoji: boolean }[] = [];
  while ((em = EMOJI_SPLIT_RE.exec(text)) !== null) {
    if (em.index > lastEmj) {
      rough.push({ text: text.slice(lastEmj, em.index), isEmoji: false });
    }
    rough.push({ text: em[0], isEmoji: true });
    lastEmj = em.index + em[0].length;
  }
  if (lastEmj < text.length) {
    rough.push({ text: text.slice(lastEmj), isEmoji: false });
  }

  for (const chunk of rough) {
    if (chunk.isEmoji) {
      out.push({ text: chunk.text, kind: "emoji" });
      continue;
    }
    // Normalize unicode ellipsis to 3 crisp dots on FM fonts
    const normalized = isLegacyFm ? chunk.text.replace(/\u2026/g, "...") : chunk.text;

    if (!isLegacyFm) {
      // Unicode font: keep Sinhala + punctuation together, but protect `…` via fallback if needed
      if (normalized.includes("\u2026")) {
        const parts = normalized.split(/(\u2026)/g);
        for (const p of parts) {
          if (!p) continue;
          out.push({ text: p === "\u2026" ? "..." : p, kind: p === "\u2026" ? "punct" : "sinhala" });
        }
      } else {
        out.push({ text: normalized, kind: "sinhala" });
      }
      continue;
    }

    // Legacy FM / ISI font: split Sinhala runs vs punctuation/dots/Latin runs
    let lastSi = 0;
    SINHALA_RUN_RE.lastIndex = 0;
    let sm: RegExpExecArray | null;
    while ((sm = SINHALA_RUN_RE.exec(normalized)) !== null) {
      if (sm.index > lastSi) {
        const nonSi = normalized.slice(lastSi, sm.index);
        out.push({ text: nonSi, kind: nonSi.trim() ? "punct" : "sinhala" });
      }
      const siText =
        font?.encoding === "wijesekara_fm"
          ? unicodeToWijesekaraFm(sm[0], font.supported_codepoints)
          : sm[0];
      out.push({ text: siText, kind: "sinhala" });
      lastSi = sm.index + sm[0].length;
    }
    if (lastSi < normalized.length) {
      const tail = normalized.slice(lastSi);
      out.push({ text: tail, kind: tail.trim() ? "punct" : "sinhala" });
    }
  }

  return out;
}

export function formatSinhalaForFont(text: string, font?: StudioFontEntry | null): string {
  if (!text || !font || font.encoding !== "wijesekara_fm") return text;
  return text
    .split("\n")
    .map((line) => unicodeToWijesekaraFm(line, font.supported_codepoints))
    .join("\n");
}

export function buildFontFaceCss(fonts: StudioFontEntry[], apiBase: string): string {
  const toAbs = (raw: string) =>
    raw.startsWith("http") || raw.startsWith("blob:") ? raw : `${apiBase}${raw}`;
  return fonts
    .filter((f) => Boolean(f.regular_url || f.bold_url || f.url))
    .flatMap((f) => {
      const regUrl = f.regular_url || "";
      const boldUrl = f.bold_url || "";
      const mkRule = (rawUrl: string, weightSpec: string) => {
        const fullUrl = toAbs(rawUrl);
        const fmt = fullUrl.toLowerCase().endsWith(".otf") ? "opentype" : "truetype";
        return `@font-face { font-family: "${f.family}"; src: url("${fullUrl}") format("${fmt}"); font-weight: ${weightSpec}; font-style: normal; font-display: swap; }`;
      };
      if (regUrl && boldUrl && regUrl !== boldUrl) {
        return [mkRule(regUrl, "400"), mkRule(boldUrl, "700")];
      }
      const single = regUrl || boldUrl || f.url!;
      return [mkRule(single, "100 900")];
    })
    .join("\n");
}

export function applyBrightnessToHex(hexStr: string, fb: number): string {
  const cleaned = (hexStr || "#FFFFFF").trim().replace(/^#/, "");
  if (cleaned.length !== 6) return "#FFFFFF";
  let r = parseInt(cleaned.slice(0, 2), 16);
  let g = parseInt(cleaned.slice(2, 4), 16);
  let b = parseInt(cleaned.slice(4, 6), 16);
  if (isNaN(r) || isNaN(g) || isNaN(b)) return "#FFFFFF";
  const clamped = Math.max(0.4, Math.min(2.0, fb));
  if (clamped < 1.0) {
    r = Math.round(Math.max(0, Math.min(255, r * clamped)));
    g = Math.round(Math.max(0, Math.min(255, g * clamped)));
    b = Math.round(Math.max(0, Math.min(255, b * clamped)));
  } else if (clamped > 1.0) {
    const lift = Math.min(1.0, (clamped - 1.0) * 0.65);
    r = Math.round(Math.max(0, Math.min(255, r + (255 - r) * lift)));
    g = Math.round(Math.max(0, Math.min(255, g + (255 - g) * lift)));
    b = Math.round(Math.max(0, Math.min(255, b + (255 - b) * lift)));
  }
  return `#${r.toString(16).padStart(2, "0")}${g.toString(16).padStart(2, "0")}${b.toString(16).padStart(2, "0")}`.toUpperCase();
}
