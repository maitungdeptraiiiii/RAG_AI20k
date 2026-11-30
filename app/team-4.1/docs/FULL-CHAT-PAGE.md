# Hướng dẫn xây trang chat toàn màn hình (`#chat`)

Tài liệu hướng dẫn từng bước dựng trang chat **toàn màn hình**, **độc lập** với ô chat nổi hiện có, và
**dùng lại API sẵn có** (`POST /api/v1/agent/chat`). Làm lần lượt từ Bước 1 đến Bước 6; mỗi bước có
mục "Tự kiểm tra", qua rồi mới sang bước sau.

Quy ước: **PHẢI** / **KHÔNG** là yêu cầu bắt buộc. Muốn làm khác thì hỏi trước, không tự đổi.

---

## 0. Kết quả cần đạt

Mở `http://localhost:5173/#chat` thấy:

```
┌──────────────────────────────────────────────────────────┐
│ [V] Trợ lý VinFast                [+ Cuộc trò chuyện mới]│  header cố định
├──────────────────────────────────────────────────────────┤
│              ┌──────────── tối đa 760px ───────────┐     │
│              │                  [câu người dùng]  │     │  vùng tin nhắn
│              │ ✦ Câu trả lời Markdown [1]…        │     │  (chỉ vùng này cuộn)
│              │   ▸ Nguồn tham khảo (3)            │     │
│              └────────────────────────────────────┘     │
├──────────────────────────────────────────────────────────┤
│              ┌──────────────────────────────── [➤]┐     │  ô nhập cố định
│              └────────────────────────────────────┘     │
│              Thông tin tham khảo · Kiểm tra nguồn trích  │
└──────────────────────────────────────────────────────────┘
```

| Có | Không có |
|---|---|
| Gửi câu hỏi, câu trả lời Markdown, nguồn trích dẫn, hình minh họa | Header/footer/menu của website |
| 4 câu hỏi gợi ý khi chưa có tin nhắn | Nút chat nổi góc phải |
| Nút "Cuộc trò chuyện mới" | Danh sách nhiều cuộc trò chuyện / sidebar |
| Enter gửi, Shift+Enter xuống dòng, gõ Telex/VNI không bị gửi giữa chừng | Ô chọn mẫu xe |
| Giữ cuộc trò chuyện khi F5 (mất khi đóng tab) | Streaming, nút dừng |
| Đang chờ / lỗi / gửi lại | Link `#chat` trên menu chính |
| Dùng được ở màn hình 375px | Đổi backend, đổi `api.ts` |

Lý do một số mục bị loại:
- **Ô chọn mẫu xe:** `getCatalog()` gọi `GET /api/v1/catalog/vehicles`, endpoint này **chưa có** ở backend.
- **Streaming / nút dừng:** backend không stream; `ask()` không nhận `AbortSignal`.

## 1. Chuẩn bị

1. Chạy backend: `uvicorn src.api.main:app --reload` (từ `app/team-4.1`).
2. Chạy frontend: `cd frontend && npm run dev`, mở `http://localhost:5173`.
3. Đọc qua các file sẽ dùng lại, **không sửa** chúng:
   - `src/api.ts`: hàm `ask()`, `safeUrl()`, kiểu `ChatAnswer`, `Figure`.
   - `src/markdown.tsx`: component `Markdown`.
   - `src/main.tsx`: component `Chat` (ô chat cũ), để đối chiếu hành vi.

### Hợp đồng API (đã có, không đổi)

```ts
ask(question: string, history: History[], model: string, sessionId: string): Promise<ChatAnswer>
```

`ask()` đã tự làm những việc dưới đây, trang mới **KHÔNG** làm lại:
- Gọi `POST /api/v1/agent/chat`, timeout 120 giây, ném `Error` có thông báo tiếng Việt khi lỗi.
- Chỉ gửi 10 lượt lịch sử cuối và cắt mỗi lượt còn 4000 ký tự. Backend nhận tối đa 12 lượt
  (`AgentChatRequest.history`), nên không bao giờ bị 422 vì lịch sử dài.
- Nếu `model` khác rỗng thì chèn 2 lượt "Xe của tôi là …". Trang mới **PHẢI** truyền `model = ''`.

Ràng buộc phía backend mà trang **PHẢI** tôn trọng:

| Trường | Giới hạn | Trang làm gì |
|---|---|---|
| `question` | 1–2000 ký tự | `trim()` trước khi gửi; ô nhập `maxLength={2000}` |
| `session_id` | 1–100 ký tự | Một mã cố định cho cả cuộc trò chuyện |

Dùng các trường của `ChatAnswer`: `answer`, `behavior`, `citations`, `figures`. **KHÔNG** hiển thị
`steps`, `trace`, `figures_offered`, `llm_calls`, `latency_ms`.

---

## Bước 1 — Tách helper dùng chung

`answerText()` và `groupFigures()` đang nằm cục bộ trong `main.tsx`. Trang mới cũng cần hai hàm này.
Quy tắc team là **một nguồn sự thật**, nên **PHẢI** chuyển chúng ra file chung, **KHÔNG** copy.

**1a.** Tạo `frontend/src/chat-utils.ts` với nội dung đúng như sau (chuyển nguyên văn từ `main.tsx`):

```ts
import type { ChatAnswer, Figure } from './api';

export type Message = { role: 'user' | 'assistant'; text: string; response?: ChatAnswer };

// Backend nối "Xem số X trên hình …" vào cuối answer; UI đã hiện hình nên bỏ câu đó.
const FIGURE_REF = /\n*Xem số [^\n]*trên hình [^\n]*\.\s*$/;
export function answerText(message: Message) {
  return message.response?.figures?.length ? message.text.replace(FIGURE_REF, '') : message.text;
}
// Một hình có thể được trích nhiều số: gom theo figure_id, mỗi hình một ảnh.
export function groupFigures(figures: Figure[] = []) {
  const groups = new Map<string, { figure: Figure; callouts: Figure[] }>();
  for (const figure of figures) {
    const group = groups.get(figure.figure_id) ?? { figure, callouts: [] };
    group.callouts.push(figure); groups.set(figure.figure_id, group);
  }
  return [...groups.values()];
}
```

**1b.** Sửa `frontend/src/main.tsx`, đúng 3 chỗ, **không** sửa gì khác:
1. Xóa khối từ dòng `// Backend nối "Xem số X trên hình …"` đến hết hàm `groupFigures` (đã chuyển đi).
2. Xóa dòng `type Message = { role: 'user' | 'assistant'; text: string; response?: ChatAnswer };`.
3. Thay dòng import api:
   ```ts
   // cũ
   import { ask, safeUrl, type ChatAnswer, type Figure } from './api';
   // mới
   import { ask, safeUrl } from './api';
   import { answerText, groupFigures, type Message } from './chat-utils';
   ```

**Tự kiểm tra Bước 1**
- `npx tsc -b` không lỗi. Nếu báo `'ChatAnswer' is declared but never used` thì bước 3 chưa bỏ import thừa.
- Mở `#home` và bấm nút chat nổi, rồi mở `#consult`: chat hỏi đáp **y như trước**, hình và nguồn vẫn hiện.

## Bước 2 — Thêm route `#chat`

Website định tuyến bằng hash trong `frontend/src/website.tsx`. Sửa đúng 4 chỗ:

```ts
// (1) import, đặt cạnh import AdminVehicles
import { ChatPage } from './chat-page';

// (2) kiểu Page
type Page = 'home' | 'vehicles' | 'compare' | 'consult' | 'admin' | 'chat';

// (3) trong currentPage(): thay dòng `if (hash === 'admin') return 'admin';`
if (hash === 'admin' || hash === 'chat') return hash;

// (4) trong Website(): thêm NGAY SAU dòng `if (embedded) return <Chat mode="embed" … />;`
if (page === 'chat') return <ChatPage />;
```

Lưu ý:
- Dòng (4) **PHẢI** nằm **sau mọi `useState`/`useEffect`** của `Website`, như dòng `embedded`. Nếu đặt lên trên
  hook, React báo lỗi "Rendered fewer hooks than expected" khi chuyển từ `#home` sang `#chat`.
- Return sớm ở (4) đã bỏ header, footer và nút chat nổi. **KHÔNG** thêm điều kiện ẩn từng phần.
- **KHÔNG** thêm `chat` vào mảng `links`, vì trang không hiện trên menu.
- Listener `hashchange` sẵn có đã cập nhật `page`, nên không cần thêm code điều hướng.

Để kiểm tra riêng bước này, tạm tạo `chat-page.tsx` với `export function ChatPage() { return <div>chat</div>; }`
rồi thay bằng nội dung thật ở Bước 3.

**Tự kiểm tra Bước 2**
- `#chat` chỉ hiện chữ "chat", không có header/footer/nút chat nổi.
- Sửa URL từ `#chat` sang `#home`: trang chủ hiện lại đầy đủ.

## Bước 3 — Component `ChatPage`

Tạo `frontend/src/chat-page.tsx` với nội dung sau. Đoạn này đã chạy thử qua `tsc` và `vite build`.

```tsx
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ArrowDown, Plus, RotateCcw, Send, ShieldCheck, Sparkles } from 'lucide-react';
import { ask, safeUrl } from './api';
import { answerText, groupFigures, type Message } from './chat-utils';
import { Markdown } from './markdown';

const STORAGE_KEY = 'vinfast.fullchat.v1';
const MAX_STORED = 30;
const MAX_CHARS = 2000;
const NEAR_BOTTOM_PX = 120;
const SUGGESTIONS = [
  'Đèn báo áp suất lốp màu vàng nghĩa là gì?',
  'Cách sạc VF 5 tại nhà như thế nào?',
  'Chính sách bảo hành pin của VF 8 ra sao?',
  'Tìm xưởng dịch vụ VinFast ở Hà Nội',
];
const BEHAVIOR_LABEL = { clarify: 'Cần thêm thông tin', abstain: 'Chưa đủ nguồn để trả lời' } as const;

// crypto.randomUUID chỉ có trong secure context (https/localhost); mở qua IP LAN thì không có.
const newId = () => globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

type Saved = { sessionId: string; messages: Message[] };
function restore(): Saved {
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? 'null');
    if (typeof saved?.sessionId === 'string' && Array.isArray(saved.messages)
      && saved.messages.every((m: Message) => (m?.role === 'user' || m?.role === 'assistant') && typeof m.text === 'string')) {
      return saved;
    }
  } catch { /* storage bị chặn hoặc dữ liệu hỏng: bắt đầu mới */ }
  return { sessionId: newId(), messages: [] };
}
function save(value: Saved | null) {
  try {
    if (value) sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...value, messages: value.messages.slice(-MAX_STORED) }));
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch { /* không lưu được thì thôi, trang vẫn chạy */ }
}

export function ChatPage() {
  const [initial] = useState(restore);
  const [messages, setMessages] = useState<Message[]>(initial.messages);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [atBottom, setAtBottom] = useState(true);
  const session = useRef(initial.sessionId);
  const busy = useRef(false);
  const scroller = useRef<HTMLDivElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);

  useEffect(() => { textarea.current?.focus(); }, []);
  useEffect(() => { save({ sessionId: session.current, messages }); }, [messages]);
  // Tự giãn ô nhập theo nội dung; CSS max-height giới hạn khoảng 6 dòng.
  useLayoutEffect(() => {
    const el = textarea.current;
    if (el) { el.style.height = 'auto'; el.style.height = `${el.scrollHeight}px`; }
  }, [input]);
  // Chỉ tự cuộn khi người dùng đang ở gần cuối; đang kéo lên đọc thì không giật xuống.
  // Cuộn tức thời (không smooth): cuộn mượt phát nhiều sự kiện scroll giữa chừng làm atBottom tạm sai.
  useEffect(() => {
    if (atBottom) scroller.current?.scrollTo({ top: scroller.current.scrollHeight });
  }, [messages, loading, atBottom]);

  function onScroll() {
    const el = scroller.current;
    if (el) setAtBottom(el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM_PX);
  }
  function toBottom() {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: 'smooth' });
  }

  async function send(text: string) {
    const question = text.trim();
    if (!question || busy.current) return;
    busy.current = true; setLoading(true); setError(''); setAtBottom(true);
    const history = messages.map(m => ({ role: m.role, content: m.text }));  // lấy TRƯỚC khi thêm câu mới
    setMessages(previous => [...previous, { role: 'user', text: question }]);
    setInput('');
    try {
      const response = await ask(question, history, '', session.current);
      setMessages(previous => [...previous, { role: 'assistant', text: response.answer, response }]);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Không kết nối được backend.');
      setInput(question);
      setMessages(previous => previous.slice(0, -1));
    } finally {
      busy.current = false; setLoading(false); textarea.current?.focus();
    }
  }

  function startOver() {
    if (busy.current) return;
    if (messages.length && !window.confirm('Bắt đầu cuộc trò chuyện mới?')) return;
    session.current = newId();
    setMessages([]); setInput(''); setError(''); save(null);
    textarea.current?.focus();
  }

  return <div className="fullchat">
    <header className="fullchat-header">
      <a className="fullchat-brand" href="#home" aria-label="Về trang chủ"><span className="brand-symbol">V</span><strong>Trợ lý VinFast</strong></a>
      <button className="fullchat-new" onClick={startOver} disabled={loading} aria-label="Cuộc trò chuyện mới"><Plus size={17} /><span>Cuộc trò chuyện mới</span></button>
    </header>

    <div className="fullchat-messages" ref={scroller} onScroll={onScroll}>
      <div className="fullchat-column">
        {messages.length === 0 && <div className="fullchat-welcome">
          <Sparkles size={30} />
          <h1>Mình có thể giúp gì cho bạn?</h1>
          <p>Hỏi về cách dùng xe, sạc, bảo hành hoặc địa điểm dịch vụ VinFast.</p>
          <div className="fullchat-suggestions">{SUGGESTIONS.map(s => <button key={s} onClick={() => send(s)} disabled={loading}>{s}</button>)}</div>
        </div>}

        <div aria-live="polite" aria-relevant="additions">{messages.map((m, index) => m.role === 'user'
          ? <div className="fullchat-user" key={index}><p>{m.text}</p></div>
          : <div className="fullchat-assistant" key={index}>
            <span className="fullchat-avatar" aria-hidden="true"><Sparkles size={15} /></span>
            <div>
              {m.response && m.response.behavior !== 'answer' && <span className="fullchat-behavior">{BEHAVIOR_LABEL[m.response.behavior]}</span>}
              <Markdown text={answerText(m)} />
              {groupFigures(m.response?.figures).map(({ figure, callouts }) => <figure className="fullchat-figure" key={figure.figure_id}>
                <a href={safeUrl(figure.image_url)} target="_blank" rel="noreferrer" title="Mở ảnh lớn"><img src={safeUrl(figure.image_url)} alt={`Hình ${figure.label}`} loading="lazy" /></a>
                <figcaption><ul>{callouts.map(c => <li key={c.callout}><span className="callout-badge">{c.callout}</span>{c.callout_text}</li>)}</ul><small>Hình {figure.label} · theo hướng dẫn sử dụng</small></figcaption>
              </figure>)}
              {!!m.response?.citations.length && <details className="fullchat-sources">
                <summary>Nguồn tham khảo ({m.response.citations.length})</summary>
                {m.response.citations.map((c, i) => <blockquote key={i}>
                  <strong>[{c.marker}] {c.title}</strong>
                  <small>{c.page_start != null ? `Trang ${c.page_start}` : c.section_path?.join(' > ') || c.locator}</small>
                  <p>{c.quote}</p>
                  {safeUrl(c.source_uri) && <a href={safeUrl(c.source_uri)} target="_blank" rel="noreferrer">Mở nguồn ↗</a>}
                </blockquote>)}
              </details>}
            </div>
          </div>)}</div>

        {loading && <p role="status" className="fullchat-status">Đang tìm thông tin và soạn câu trả lời…</p>}
        {error && <div role="alert" className="fullchat-error"><span>{error}</span><button onClick={() => send(input)} disabled={!input.trim()}><RotateCcw size={14} /> Gửi lại</button></div>}
      </div>
    </div>

    {!atBottom && messages.length > 0 && <button className="fullchat-jump" onClick={toBottom} aria-label="Xuống tin mới nhất"><ArrowDown size={16} /> Tin mới</button>}

    <footer className="fullchat-footer">
      <form className="fullchat-composer" onSubmit={e => { e.preventDefault(); send(input); }}>
        <label className="sr-only" htmlFor="fullchat-input">Nhập câu hỏi của bạn</label>
        <textarea id="fullchat-input" ref={textarea} rows={1} maxLength={MAX_CHARS} value={input} placeholder="Bạn muốn tìm hiểu điều gì?"
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => {
            // isComposing: đang gõ dấu bằng IME (Telex/VNI) thì Enter chỉ chốt chữ, không gửi.
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(input); }
          }} />
        {input.length > MAX_CHARS - 200 && <span className="fullchat-counter">{input.length}/{MAX_CHARS}</span>}
        <button type="submit" disabled={loading || !input.trim()} aria-label="Gửi tin nhắn"><Send size={17} /></button>
      </form>
      <p className="fullchat-note"><ShieldCheck size={12} /> Thông tin tham khảo · Kiểm tra nguồn trích dẫn</p>
    </footer>
  </div>;
}
```

### Giải thích những chỗ dễ làm sai

| Chỗ | Làm đúng | Làm sai thường gặp |
|---|---|---|
| `newId()` | Có dự phòng khi thiếu `crypto.randomUUID` | Gọi thẳng `crypto.randomUUID()`: mở qua IP LAN (`http://192.168.x.x:5173`) thì **trắng trang**, vì hàm chỉ có ở https/localhost |
| `busy` (ref) | Chặn gửi đúp bằng `useRef` | Chỉ dựa vào `loading`: `setState` bất đồng bộ nên bấm Enter 2 lần nhanh vẫn gửi 2 request |
| `history` | Lấy từ `messages` **trước** khi thêm câu mới | Lấy sau khi thêm: câu hỏi bị gửi 2 lần (trong `question` và trong `history`) |
| `content` của history | `m.text` (chữ gốc) | Dùng `answerText(m)` (chữ đã cắt câu "Xem số…") |
| Khi lỗi | Trả câu hỏi về ô nhập, bỏ bong bóng câu hỏi vừa thêm | Để bong bóng câu hỏi "treo" không có trả lời; tự gửi lại |
| Enter | Bỏ qua khi `e.nativeEvent.isComposing` | Không kiểm tra: gõ Telex "đèn" rồi Enter thì gửi "đè" |
| Ô nhập | `<textarea>`, tự giãn, tối đa khoảng 6 dòng | `<input>`: không xuống dòng được |
| Ô nhập khi đang chờ | **Không** khóa textarea, chỉ khóa nút gửi | Khóa cả textarea: người dùng không soạn trước câu tiếp được |
| Cuộn | Chỉ tự cuộn khi đang ở gần cuối (< 120px), cuộn **tức thời** | Luôn cuộn: đang đọc câu cũ bị giật xuống. Cuộn `smooth` trong effect: sự kiện scroll giữa chừng làm nút "Tin mới" nhấp nháy |
| Câu của người dùng | Chữ thường, `white-space: pre-wrap` | Render qua `Markdown`: người dùng gõ `**` bị đổi định dạng |
| Câu trả lời | `<Markdown text={answerText(m)} />` | `dangerouslySetInnerHTML`: lỗ hổng XSS. **KHÔNG** dùng ở bất kỳ đâu |
| Link/ảnh | Luôn qua `safeUrl()`; link mở tab mới có `rel="noreferrer"` | Dùng thẳng `source_uri`/`image_url` từ API |
| Nhãn hành vi | Chỉ hiện khi `behavior` là `clarify`/`abstain` | Hiện "answer" cho mọi câu |
| Lưu trữ | `sessionStorage`, bọc `try/catch`, kiểm tra dạng dữ liệu, tối đa 30 tin | `localStorage`: câu hỏi có thể chứa thông tin cá nhân và tồn tại mãi. Không `try/catch`: chế độ ẩn danh/chặn storage làm vỡ trang |
| Cuộc trò chuyện mới | Hỏi xác nhận khi đã có tin; tạo `sessionId` mới; xóa bản lưu; không làm gì khi đang chờ | Giữ `sessionId` cũ: backend coi là cùng một phiên |
| Câu gợi ý | Mảng `SUGGESTIONS` riêng | Dùng lại mảng `actions` của ô chat cũ: các câu như "Tôi muốn dự toán trả góp" là lối vào tư vấn bán hàng, không phải câu hỏi agent trả lời được bằng tài liệu |

Muốn đổi 4 câu gợi ý thì chỉ sửa mảng `SUGGESTIONS`. Mỗi câu nên là câu hỏi có đáp án trong sách hướng dẫn
hoặc chính sách đã nạp.

**Tự kiểm tra Bước 3:** `npx tsc -b` không lỗi. Giao diện lúc này chưa có CSS nên còn xấu; đó là bình thường.

## Bước 4 — CSS

Thêm **vào cuối** `frontend/src/styles.css`:

```css
/* Trang chat toàn màn hình (#chat). Tiền tố fullchat- để không đụng .chat-* của ô chat cũ. */
.fullchat{height:100dvh;display:grid;grid-template-rows:auto 1fr auto;background:#f5f8fc;position:relative}
.fullchat-header{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 24px;border-bottom:1px solid #e4ebf5;background:white}
.fullchat-brand{display:flex;align-items:center;gap:10px;color:inherit;text-decoration:none}
.fullchat-new{display:inline-flex;align-items:center;gap:8px;padding:9px 14px;border:1px solid #dce6f3;border-radius:10px;background:white;color:#46607e;font:inherit;cursor:pointer}
.fullchat-new:disabled{opacity:.5;cursor:default}
.fullchat-messages{overflow-y:auto;min-height:0}
.fullchat-column{max-width:760px;margin:0 auto;padding:24px 16px}
.fullchat-welcome{text-align:center;padding:8vh 0 24px;color:#46607e}
.fullchat-welcome h1{font-size:26px;font-weight:550;margin:12px 0 8px;color:#203047}
.fullchat-suggestions{display:grid;grid-template-columns:repeat(2,1fr);gap:10px;margin-top:24px}
.fullchat-suggestions button{padding:14px;border:1px solid #dce6f3;border-radius:12px;background:white;text-align:left;font:inherit;font-size:14px;color:#203047;cursor:pointer}
.fullchat-user{display:flex;justify-content:flex-end;margin:16px 0}
.fullchat-user p{margin:0;max-width:75%;padding:10px 14px;border-radius:16px;background:rgba(37,99,235,.10);white-space:pre-wrap;overflow-wrap:anywhere}
.fullchat-assistant{display:grid;grid-template-columns:28px 1fr;gap:10px;margin:16px 0;line-height:1.7;overflow-wrap:anywhere}
.fullchat-avatar{width:28px;height:28px;border-radius:50%;display:grid;place-items:center;background:#e8f0fe;color:#175ee8}
.fullchat-behavior{display:inline-block;font-size:12px;padding:2px 10px;border-radius:20px;background:#fff6e0;color:#a35f00;margin-bottom:6px}
.fullchat-figure{margin:12px 0;padding:10px;border:1px solid #dce6f3;border-radius:12px;background:white}
.fullchat-figure img{max-width:100%;height:auto;border-radius:8px}
.fullchat-figure ul{padding-left:0;list-style:none;margin:8px 0}
.fullchat-sources{margin-top:10px;font-size:13px}
.fullchat-sources summary{cursor:pointer;color:#245fc7}
.fullchat-sources blockquote{margin:8px 0;padding:10px 12px;border-left:3px solid #dce6f3;background:white;border-radius:8px}
.fullchat-sources small{display:block;color:#7e8ca0}
.fullchat-status{color:#7e8ca0;font-size:14px}
.fullchat-error{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 14px;border-radius:10px;background:#fdecec;color:#8a1c1c;font-size:14px}
.fullchat-error button{display:inline-flex;align-items:center;gap:6px;border:0;background:white;border-radius:8px;padding:6px 10px;font:inherit;cursor:pointer}
.fullchat-jump{position:absolute;left:50%;transform:translateX(-50%);bottom:120px;display:inline-flex;align-items:center;gap:6px;padding:8px 14px;border:1px solid #dce6f3;border-radius:20px;background:white;box-shadow:0 4px 16px #24487820;cursor:pointer}
.fullchat-footer{padding:12px 16px max(12px,env(safe-area-inset-bottom));border-top:1px solid #e4ebf5;background:white}
.fullchat-composer{max-width:760px;margin:0 auto;display:flex;align-items:flex-end;gap:8px;border:1px solid #dce6f3;border-radius:14px;padding:8px 8px 8px 14px;background:white}
.fullchat-composer textarea{flex:1;border:0;outline:0;resize:none;font:inherit;font-size:15px;line-height:1.5;max-height:9em;overflow-y:auto;background:transparent;padding:6px 0}
.fullchat-composer button{width:38px;height:38px;border:0;border-radius:10px;background:var(--blue);color:white;display:grid;place-items:center;cursor:pointer}
.fullchat-composer button:disabled{opacity:.4;cursor:default}
.fullchat-counter{font-size:12px;color:#a35f00;align-self:center}
.fullchat-note{max-width:760px;margin:6px auto 0;font-size:11px;color:#92a1b7;display:flex;align-items:center;gap:6px}
@media (max-width:640px){
  .fullchat-header{padding:10px 16px}
  .fullchat-new span{display:none}
  .fullchat-suggestions{grid-template-columns:1fr}
  .fullchat-user p{max-width:85%}
}
```

Quy tắc:
- Mọi class mới **PHẢI** có tiền tố `fullchat-`.
- **KHÔNG** dùng hay sửa `.chat-page`, `.chat-panel`, `.chat-body`, `.composer`, `.chat-sources`,
  `.chat-figure`, `.message`… Các class này thuộc ô chat cũ; riêng `.chat-page` là chế độ `mode="page"`
  của trang `#consult`. Đặt trùng tên sẽ làm vỡ trang Tư vấn.
- Class cũ **được dùng lại** (không sửa): `brand-symbol`, `callout-badge`, `sr-only`, `cite`, `md-table`,
  `md-table-wrap` (hai class sau do `Markdown` tự sinh).
- Chiều cao trang là `100dvh`, không phải `100vh`: trên điện thoại `100vh` bị thanh địa chỉ che mất ô nhập.
- `.fullchat-messages` có `min-height: 0`. Thiếu dòng này thì vùng tin nhắn không cuộn được trong grid,
  cả trang bị đẩy dài ra.
- Ô nhập có `padding-bottom: max(12px, env(safe-area-inset-bottom))` để không bị thanh home của iPhone che.
  `index.html` đã có `viewport-fit=cover`; **không** sửa `index.html`.

## Bước 5 — Kiểm tra

Từ `app/team-4.1/frontend`: `npx tsc -b` và `npx vite build` **PHẢI** qua.

Kiểm tay (backend ở :8000, `npm run dev`); mở DevTools → Network để xem request:

| # | Thao tác | Kết quả đúng |
|---|---|---|
| 1 | Mở `/#chat` | Không header/footer website, không nút chat nổi; con trỏ ở ô nhập |
| 2 | Bấm một câu gợi ý | Bong bóng câu hỏi bên phải → "Đang tìm thông tin…" → câu trả lời có `[n]` và "Nguồn tham khảo" |
| 3 | Gõ Telex "đèn" và bấm Enter lúc chữ chưa chốt | Không gửi giữa chừng |
| 4 | Shift+Enter | Xuống dòng, không gửi; ô nhập giãn ra, quá 6 dòng thì cuộn trong ô |
| 5 | Bấm Enter 2 lần thật nhanh | Network chỉ có **một** request `agent/chat` |
| 6 | Tắt backend rồi gửi | Khung lỗi đỏ + "Gửi lại"; câu hỏi trở về ô nhập; không còn bong bóng câu hỏi treo |
| 7 | Bật lại backend, bấm "Gửi lại" | Gửi được, khung lỗi biến mất |
| 8 | Hỏi tiếp "còn VF 6 thì sao?" | Request body có `history` gồm câu 1 và câu trả lời 1; `session_id` giống request trước; `model` không xuất hiện trong history |
| 9 | Hỏi hơn 7 lượt | Mọi request đều 200, không 422 |
| 10 | F5 | Cuộc trò chuyện còn nguyên. Đóng tab rồi mở lại thì mất |
| 11 | "Cuộc trò chuyện mới" | Hỏi xác nhận; xong thì về màn hình gợi ý; request sau có `session_id` mới |
| 12 | Hỏi câu có hình (ví dụ đèn báo) | Ảnh hiện kèm số chú thích; cuối câu trả lời không còn câu "Xem số … trên hình" |
| 13 | Đang chờ trả lời thì kéo lên đọc | Không bị giật xuống; có nút "↓ Tin mới", bấm thì xuống cuối |
| 14 | DevTools chế độ 375px | Không cuộn ngang; nút "Cuộc trò chuyện mới" chỉ còn icon `+`; gợi ý xếp một cột |
| 15 | Mở qua IP LAN `http://<ip>:5173/#chat` | Không trắng trang |
| 16 | Chế độ ẩn danh của trình duyệt | Trang vẫn chạy (lưu có thể không hoạt động, nhưng không lỗi) |
| 17 | Mở `#home` (nút chat nổi) và `#consult` | Hoạt động y như trước khi sửa |
| 18 | Dùng phím Tab | Thứ tự: logo → "Cuộc trò chuyện mới" → câu gợi ý → ô nhập → nút gửi; mọi nút bấm được bằng Enter/Space |

## Bước 6 — Rà lại phạm vi trước khi bàn giao

`git status` chỉ được có đúng các file sau:

| File | Thay đổi |
|---|---|
| `frontend/src/chat-utils.ts` | **Mới** |
| `frontend/src/chat-page.tsx` | **Mới** |
| `frontend/src/main.tsx` | Bỏ 2 hàm, 1 kiểu, 1 hằng đã chuyển đi; sửa dòng import |
| `frontend/src/website.tsx` | 4 chỗ ở Bước 2 |
| `frontend/src/styles.css` | Thêm khối `fullchat-` ở cuối file |

Nếu có file khác (`api.ts`, `markdown.tsx`, `index.html`, `package.json`, file backend…) bị đổi thì hoàn tác
phần đó. Thay đổi ngoài danh sách trên phải được đồng ý trước.

---

## Phụ lục — Tool bảng trong `/agent/chat`

`POST /api/v1/agent/chat` (prompt `agent.v9.md`) có `search_docs` và các tool bảng: `get_vehicle_info`
(giá, màu, ưu đãi, mô tả, so sánh), `filter_vehicles`, `estimate_on_road_cost`, `estimate_installment`,
`find_location`. Nguồn
bảng dùng chung dãy `[n]` với đoạn tài liệu; citation của nguồn bảng có `kind: "table"`, không có
`page_start`, vị trí nằm ở `locator`. Khối "Nguồn tham khảo" (Bước 3) đã xử lý trường hợp này:
không có trang thì hiện `section_path`, rồi tới `locator`. Không cần sửa `ask()` hay `api.ts`.
