export function escapeXml(s: string): string {
  return String(s).replace(/&/g, "\&amp;").replace(/</g, "\&lt;").replace(/>/g, "\&gt;").replace(/"/g, "\&quot;").replace(/'/g, "\&#39;");
}
export function truncate(s: string, n = 200): string {
  if (!s || s.length <= n) return s;
  return s.slice(0, n - 1).replace(/\s+\S*$/, "") + "…";
}
