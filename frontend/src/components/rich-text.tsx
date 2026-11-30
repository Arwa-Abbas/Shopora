import type { ReactNode } from "react";

/**
 * Renders the small slice of markdown the assistant writes: paragraphs, "-" and "1." lists,
 * **bold** and *italic*. It builds React nodes directly (never raw HTML), so message text,
 * which can include catalog titles, cannot inject markup.
 */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|\*[^*\s][^*]*\*)/g).map((part, index) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <strong key={index}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) return part.slice(1, -1);
    return part.replace(/[*_`]/g, "");
  });
}

function stripCardDetails(line: string): string {
  const trimmed = line.trim();
  const markdownItem = trimmed.match(/^([-•]|\d+\.)\s*(.*)$/);
  const value = markdownItem ? markdownItem[2] : trimmed;
  const boldTitle = value.match(/^\*\*([^*]+)\*\*/);
  if (boldTitle) {
    const tail = value.slice(boldTitle[0].length).trim();
    if (/^(?:—|–|-)\s*(?:[$€£]|price|rating|unrated)/i.test(tail)) {
      return `**${boldTitle[1]}**`;
    }
  }
  return value
    .replace(/\s+[—–-]\s+\$[\d,.]+(?:\s*\([^)]*\))?/g, "")
    .replace(/\s*\(\s*(?:unrated|[^)]*(?:\/5|ratings?|stars?)[^)]*)\)\s*/gi, "");
}

function stripRawJson(text: string): string {
  const trimmed = text.trim();
  if (
    (trimmed.startsWith("{") && trimmed.endsWith("}"))
    || (trimmed.startsWith("[") && trimmed.endsWith("]"))
  ) {
    try {
      JSON.parse(trimmed);
      return "I found the requested results.";
    } catch {
      // It is not valid JSON; continue cleaning as ordinary text.
    }
  }
  return text
    .replace(/```[\s\S]*?```/g, "")
    .replace(/(?:^|\n)\s*[{[][\s\S]*?(?:[}\]](?:\n|$))/g, "\n");
}

function cleanAssistantText(text: string): string {
  const withoutJson = stripRawJson(text);
  const cleaned = withoutJson
    .replace(/\r\n/g, "\n")
    .split("\n")
    .map((line) => {
      const trimmed = line.trim();
      if (/^#{1,6}\s*/.test(trimmed)) return trimmed.replace(/^#{1,6}\s*/, "");
      if (/^\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?$/.test(trimmed)) return "";
      if (trimmed.includes("|")) {
        return trimmed
          .replace(/^\||\|$/g, "")
          .split("|")
          .map((part) => part.trim())
          .filter(Boolean)
          .join(" — ");
      }
      if (/prices?\s+(?:are|come from)|historical (?:dataset )?(?:prices?|values?)|not live offers|live pricing|live prices/i.test(trimmed)) {
        return "";
      }
      return stripCardDetails(line);
    })
    .filter((line) => line.trim() !== "")
    .join("\n");
  return cleaned.trim() || "I found the requested results.";
}

function lines(block: string[]): ReactNode[] {
  return block.flatMap((line, index) => (index === 0 ? [...inline(line)] : [<br key={`br${index}`} />, ...inline(line)]));
}

export function RichText({ text }: { text: string }) {
  const blocks = cleanAssistantText(text).split(/\n{2,}/);
  return (
    <div className="rich-text">
      {blocks.map((block, blockIndex) => {
        const rows = block.split("\n").filter((row) => row.trim() !== "");
        if (rows.length === 0) return null;
        const ordered = rows.every((row) => /^\s*\d+\.\s/.test(row) || /^\s{2,}\S/.test(row)) && /^\s*\d+\.\s/.test(rows[0]);
        const bulleted = rows.every((row) => /^\s*[-•]\s/.test(row) || /^\s{2,}\S/.test(row)) && /^\s*[-•]\s/.test(rows[0]);
        if (ordered || bulleted) {
          const items: string[][] = [];
          for (const row of rows) {
            const start = row.match(/^\s*(?:\d+\.|[-•])\s+(.*)$/);
            if (start) items.push([start[1]]);
            else items[items.length - 1]?.push(row.trim());
          }
          const children = items.map((item, index) => <li key={index}>{lines(item)}</li>);
          return ordered ? <ol key={blockIndex}>{children}</ol> : <ul key={blockIndex}>{children}</ul>;
        }
        // A paragraph that opens with a plain sentence and then lists, e.g. "Top 5 picks:\n1. ..."
        const firstList = rows.findIndex((row) => /^\s*(\d+\.|[-•])\s/.test(row));
        if (firstList > 0) {
          const head = rows.slice(0, firstList);
          return (
            <div key={blockIndex}>
              <p>{lines(head)}</p>
              <RichText text={rows.slice(firstList).join("\n")} />
            </div>
          );
        }
        return <p key={blockIndex}>{lines(rows)}</p>;
      })}
    </div>
  );
}
