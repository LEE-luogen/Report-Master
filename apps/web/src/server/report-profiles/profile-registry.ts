import { readFileSync, existsSync } from "fs";
import { join, resolve } from "path";
import type { ProfileData } from "./types";

const DEFAULT_CONTRACTS_ROOT = resolve(
  process.cwd(),
  "report-contracts"
);

function getContractsRoot(): string {
  const envRoot = process.env.REPORT_CONTRACTS_ROOT;
  if (envRoot && existsSync(envRoot)) return envRoot;
  return DEFAULT_CONTRACTS_ROOT;
}

const _profileCache = new Map<string, ProfileData>();

/**
 * Load a profile by ID and version from the report-contracts registry.
 * Returns null if the profile is not found.
 */
export function loadProfile(
  profileId: string,
  profileVersion: string
): ProfileData | null {
  const cacheKey = `${profileId}@${profileVersion}`;
  if (_profileCache.has(cacheKey)) return _profileCache.get(cacheKey)!;

  const root = getContractsRoot();
  const registryPath = join(root, "registry", "profiles.json");

  if (!existsSync(registryPath)) return null;

  let registry: Record<string, { versions: Record<string, string> }>;
  try {
    const raw = readFileSync(registryPath, "utf-8");
    const parsed = JSON.parse(raw);
    registry = parsed.profiles ?? {};
  } catch {
    return null;
  }

  const entry = registry[profileId];
  if (!entry) return null;

  const relPath = entry.versions[profileVersion];
  if (!relPath) return null;

  const profilePath = join(root, relPath, "profile.json");
  if (!existsSync(profilePath)) return null;

  try {
    const raw = readFileSync(profilePath, "utf-8");
    const profile = JSON.parse(raw) as ProfileData;
    _profileCache.set(cacheKey, profile);
    return profile;
  } catch {
    return null;
  }
}

/**
 * Check if a profile version satisfies a PEP 440-style version range.
 * Supports operators: >=, <=, >, <, ==, !=
 * Multiple specs separated by commas.
 */
export function isVersionInRange(version: string, range: string): boolean {
  const parts = range.split(",").map((s) => s.trim());
  for (const part of parts) {
    if (!checkSingleSpec(version, part)) return false;
  }
  return true;
}

function parseVersion(v: string): [number, number, number] | null {
  const match = v.match(/^(\d+)\.(\d+)\.(\d+)$/);
  if (!match) return null;
  return [parseInt(match[1]), parseInt(match[2]), parseInt(match[3])];
}

function compareVersions(
  a: [number, number, number],
  b: [number, number, number]
): number {
  for (let i = 0; i < 3; i++) {
    if (a[i] !== b[i]) return a[i] - b[i];
  }
  return 0;
}

function checkSingleSpec(version: string, spec: string): boolean {
  const v = parseVersion(version);
  if (!v) return false;

  const match = spec.match(/^(>=|<=|>|<|==|!=)\s*(\d+\.\d+\.\d+)$/);
  if (!match) return false;

  const op = match[1];
  const target = parseVersion(match[2]);
  if (!target) return false;

  const cmp = compareVersions(v, target);
  switch (op) {
    case ">=": return cmp >= 0;
    case "<=": return cmp <= 0;
    case ">": return cmp > 0;
    case "<": return cmp < 0;
    case "==": return cmp === 0;
    case "!=": return cmp !== 0;
    default: return false;
  }
}
