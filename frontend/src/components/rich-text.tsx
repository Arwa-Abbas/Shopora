import type { ReactNode } from "react";

/**
 * Renders the small slice of markdown the assistant writes: paragraphs, "-" and "1." lists,
 * **bold** and *italic*. It builds React nodes directly (never raw HTML), so message text,
 * which can include catalog titles, cannot inject markup.
 */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|\*[^*\s][^*]*\*)/g).map((part, index) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <strong key={index}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) return <em key={index}>{part.slice(1, -1)}</em>;
    return part;
  });
}

function lines(block: string[]): ReactNode[] {
  return block.flatMap((line, index) => (index === 0 ? [...inline(line)] : [<br key={`br${index}`} />, ...inline(line)]));
}

export function RichText({ text }: { text: string }) {
  const blocks = text.replace(/\r\n/g, "\n").split(/\n{2,}/);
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
