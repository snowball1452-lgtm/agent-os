import { readdir, readFile, stat } from "fs/promises";
import { resolve } from "path";
import type { Skill } from "./types.js";

export async function loadSkills(workspaceDir: string): Promise<Skill[]> {
  const skillsDir = resolve(workspaceDir, ".agent", "skills");
  const skills: Skill[] = [];

  try {
    const entries = await readdir(skillsDir);
    for (const entry of entries) {
      const fullPath = resolve(skillsDir, entry);
      const stats = await stat(fullPath);
      if (!stats.isDirectory()) continue;
      const skillPath = resolve(fullPath, "SKILL.md");
      try {
        const content = await readFile(skillPath, "utf-8");
        skills.push({ name: entry, description: extractDescription(content), content, path: skillPath });
      } catch {}
    }
  } catch {}

  return skills;
}

function extractDescription(content: string): string {
  const title = content.split("\n").find((line) => line.startsWith("# "));
  return title ? title.slice(2).trim() : content.slice(0, 100).trim();
}
