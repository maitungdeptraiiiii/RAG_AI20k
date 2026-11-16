import { Fragment, type ReactNode } from 'react';

// Markdown tối giản cho câu trả lời: đoạn, danh sách (-, *, 1.), bảng |…|, **đậm**, *nghiêng*, marker [n].
// React tự escape chuỗi nên không có HTML thô từ LLM lọt vào trang.
function inline(text: string): ReactNode[] {
  // *nghiêng* chỉ khi sát chữ hai đầu (không nhầm "5 * 3"); **đậm** khớp trước
  return text.split(/(\*\*[^*]+\*\*|\*(?=\S)[^*\n]*\S\*|\*\S\*|\[\d+\])/g).map((part, i) => {
    if (/^\*\*[^*]+\*\*$/.test(part)) return <strong key={i}>{part.slice(2, -2)}</strong>;
    if (/^\*\S(?:[^*\n]*\S)?\*$/.test(part)) return <em key={i}>{part.slice(1, -1)}</em>;
    if (/^\[\d+\]$/.test(part)) return <sup className="cite" key={i}>{part.slice(1, -1)}</sup>;
    return <Fragment key={i}>{part}</Fragment>;
  });
}

type Align = 'left' | 'center' | 'right' | undefined;
const SEPARATOR = /^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$/;

function cells(row: string): string[] {
  return row.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(cell => cell.trim());
}

function Table({ rows }: { rows: string[] }) {
  // Dòng thứ hai là |---|:---:| thì dòng đầu là tiêu đề; không có thì mọi dòng là thân bảng
  const hasHeader = rows.length > 1 && SEPARATOR.test(rows[1]);
  const align: Align[] = hasHeader
    // Bỏ căn phải (---:): ô thường là câu dài như "Chưa thấy thông tin…", căn trái dễ đọc hơn
    ? cells(rows[1]).map(c => (c.startsWith(':') && c.endsWith(':') ? 'center' : undefined))
    : [];
  const head = hasHeader ? cells(rows[0]) : null;
  const body = (hasHeader ? rows.slice(2) : rows).filter(r => !SEPARATOR.test(r)).map(cells);
  return <div className="md-table-wrap"><table className="md-table">
    {head && <thead><tr>{head.map((c, i) => <th key={i} style={{ textAlign: align[i] }}>{inline(c)}</th>)}</tr></thead>}
    <tbody>{body.map((row, r) => <tr key={r}>{row.map((c, i) =>
      i === 0 ? <th scope="row" key={i}>{inline(c)}</th> : <td key={i} style={{ textAlign: align[i] }}>{inline(c)}</td>)}</tr>)}</tbody>
  </table></div>;
}

export function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  let para: string[] = [];
  let table: string[] = [];
  const flush = () => {
    if (table.length) { blocks.push(<Table key={blocks.length} rows={table} />); table = []; }
    if (para.length) { blocks.push(<p key={blocks.length}>{inline(para.join(' '))}</p>); para = []; }
    if (list) {
      const items = list.items.map((item, i) => <li key={i}>{inline(item)}</li>);
      blocks.push(list.ordered ? <ol key={blocks.length}>{items}</ol> : <ul key={blocks.length}>{items}</ul>);
      list = null;
    }
  };
  for (const raw of text.split('\n')) {
    const line = raw.trim();
    const bullet = line.match(/^[-*•]\s+(.*)$/);
    const numbered = line.match(/^\d+[.)]\s+(.*)$/);
    if (!line) { flush(); continue; }
    const heading = line.match(/^#{1,3}\s+(.*)$/);
    if (heading) {
      flush();
      const level = Math.min(line.match(/^#+/)?.[0].length ?? 3, 3);
      const Heading = `h${level}` as 'h1' | 'h2' | 'h3';
      blocks.push(<Heading className="md-heading" key={blocks.length}>{inline(heading[1])}</Heading>);
      continue;
    }
    if (line.startsWith('|')) {
      if (!table.length) flush();
      table.push(line);
      continue;
    }
    if (table.length) flush();
    if (bullet || numbered) {
      const ordered = !!numbered;
      if (para.length || (list && list.ordered !== ordered)) flush();
      list ??= { ordered, items: [] };
      list.items.push((bullet ?? numbered)![1]);
      continue;
    }
    if (list) flush();
    para.push(line);
  }
  flush();
  return <div className="markdown">{blocks}</div>;
}
