import { Fragment, type ReactNode } from 'react';

// Markdown tối giản cho câu trả lời: đoạn, danh sách (-, *, 1.), bảng |…|, **đậm**, marker [n].
// React tự escape chuỗi nên không có HTML thô từ LLM lọt vào trang.
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|\[\d+\])/g).map((part, i) => {
    if (/^\*\*[^*]+\*\*$/.test(part)) return <strong key={i}>{part.slice(2, -2)}</strong>;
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
