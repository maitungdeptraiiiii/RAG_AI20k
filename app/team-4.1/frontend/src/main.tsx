import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ArrowDown, ArrowRight, CarFront, Check, ChevronLeft, Compass, Headphones, Menu, MessageCircle, Minus, RotateCcw, Send, ShieldCheck, Sparkles, CircleGauge, Wallet, X, ChartNoAxesCombined, GitCompareArrows } from 'lucide-react';
import './styles.css';
import { Website } from './website';
import { ask, safeUrl, type ChatAnswer, type Figure } from './api';
import { Markdown } from './markdown';

// Backend nối "Xem số X trên hình …" vào cuối answer; UI đã hiện hình nên bỏ câu đó.
const FIGURE_REF = /\n*Xem số [^\n]*trên hình [^\n]*\.\s*$/;
function answerText(message: { text: string; response?: ChatAnswer }) {
  return message.response?.figures?.length ? message.text.replace(FIGURE_REF, '') : message.text;
}
// Một hình có thể được trích nhiều số: gom theo figure_id, mỗi hình một ảnh.
function groupFigures(figures: Figure[] = []) {
  const groups = new Map<string, { figure: Figure; callouts: Figure[] }>();
  for (const figure of figures) {
    const group = groups.get(figure.figure_id) ?? { figure, callouts: [] };
    group.callouts.push(figure); groups.set(figure.figure_id, group);
  }
  return [...groups.values()];
}

const actions = [
  { title: 'Tư vấn chọn xe', description: 'Tìm chiếc xe dành cho bạn', icon: Compass, prompt: 'Tôi muốn được tư vấn chọn xe.' },
  { title: 'So sánh xe', description: 'Khám phá điểm khác biệt', icon: GitCompareArrows, prompt: 'Tôi muốn so sánh các mẫu xe.' },
  { title: 'Dự toán lăn bánh', description: 'Chủ động ngân sách', icon: Wallet, prompt: 'Tôi muốn dự toán chi phí lăn bánh.' },
  { title: 'Dự toán trả góp', description: 'Lên kế hoạch sở hữu xe', icon: ChartNoAxesCombined, prompt: 'Tôi muốn dự toán trả góp.' },
  { title: 'Đăng ký lái thử', description: 'Trải nghiệm trước khi chọn', icon: CircleGauge, prompt: 'Tôi muốn đăng ký lái thử.' },
  { title: 'Đăng ký tư vấn', description: 'Kết nối cùng tư vấn viên', icon: Headphones, prompt: 'Tôi muốn đăng ký tư vấn.' },
];
type Message = { role: 'user' | 'assistant'; text: string; response?: ChatAnswer };

export function Chat({ mode = 'widget', onClose, initialModel = '' }: { initialModel?: string; mode?: 'widget' | 'page' | 'embed'; onClose: () => void }) {
  // Mẫu xe do backend nhận từ chữ người dùng gõ; initialModel chỉ để trang "Hỏi về xe" đặt sẵn xe
  const [model, setModel] = useState(initialModel);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const busy = useRef(false);
  const session = useRef(crypto.randomUUID());
  useEffect(() => { setModel(initialModel); }, [initialModel]);
  const [menu, setMenu] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const end = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [messages]);

  async function send(text: string) {
    const question = text.trim();
    if (!question || busy.current) return;
    busy.current = true;
    setLoading(true); setError('');
    const history = messages.map(message => ({ role: message.role, content: message.text }));
    setMessages(previous => [...previous, { role: 'user', text: question }]);
    setInput(''); setMenu(false);
    try {
      const response = await ask(question, history, model, session.current);
      setMessages(previous => [...previous, { role: 'assistant', text: response.answer, response }]);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Không kết nối được backend.');
      setInput(question);
      setMessages(previous => previous.slice(0, -1));
    } finally {
      busy.current = false; setLoading(false); inputRef.current?.focus();
    }
  }
  function reset() {
    if (busy.current) return;
    setMessages([]); setInput(''); setMenu(false); setError('');
    session.current = crypto.randomUUID();
  }

  return <section className={`chat-panel chat-${mode}`} aria-label="Trợ lý VinFast">
      <header className="chat-header">
        <div className="assistant-avatar"><Sparkles size={21} /></div>
        <div className="header-title"><strong>Trợ lý VinFast</strong><span><i /> Đồng hành cùng bạn</span></div>
        <button className="icon-button" aria-label="Mở menu" aria-expanded={menu} onClick={() => setMenu(!menu)}><Menu size={20} /></button>
        <button className="icon-button desktop-minimize" aria-label="Thu nhỏ chatbot" onClick={onClose}><Minus size={20} /></button>
        <button className="icon-button" aria-label="Đóng chatbot" onClick={() => { onClose(); setMenu(false); }}><X size={21} /></button>
      </header>
      {menu && <nav className="chat-menu" aria-label="Menu trò chuyện">
        <button onClick={reset}><RotateCcw size={16} /> Bắt đầu lại</button>
        <button onClick={() => { setMenu(false); onClose(); }}><Minus size={16} /> Thu nhỏ cửa sổ</button>
      </nav>}

      <div className="chat-body">
        {messages.length === 0 ? <>
          <div className="welcome">
            <div className="hero-emblem"><CarFront size={37} strokeWidth={1.3} /><span className="sparkle-badge"><Sparkles size={13} /></span></div>
            <div className="welcome-tag">CÙNG BẠN CHỌN HÀNH TRÌNH</div>
            <h2>Xin chào bạn <span className="wave">✦</span></h2>
            <p>Hôm nay, mình có thể giúp gì cho bạn?</p>
          </div>
          <div className="action-grid">{actions.map(({ title, description, icon: Icon, prompt }) =>
            <button className="action-card" key={title} onClick={() => send(prompt)}>
              <span className="action-icon"><Icon size={25} strokeWidth={1.65} /></span>
              <span className="card-title">{title}</span><span className="card-description">{description}</span>
              <ArrowRight className="card-arrow" size={15} />
            </button>)}</div>
          <div className="welcome-hint"><span /> Hoặc trò chuyện theo cách của bạn <span /></div>
        </> : <>
          <button className="back-button" onClick={reset}><ChevronLeft size={16} /> Về màn hình chào</button>
          <div className="conversation" aria-live="polite" aria-relevant="additions">{messages.map((message, index) =>
            <div className={`message ${message.role}`} key={index}>
              {message.role === 'assistant' && <span className="message-avatar"><Sparkles size={15} /></span>}
              <div>{message.role === 'assistant' ? <Markdown text={answerText(message)} /> : <p>{message.text}</p>}{message.response && <>
                {message.response.citations.length > 0 && <details className="chat-sources"><summary>Nguồn tham khảo ({message.response.citations.length})</summary>{message.response.citations.map((citation, i) => <blockquote key={i}><strong>[{citation.marker}] {citation.title}</strong><small>{citation.page_start != null ? `Trang ${citation.page_start}` : citation.section_path?.join(' > ') || citation.locator}</small><p>{citation.quote}</p>{safeUrl(citation.source_uri) && <a href={safeUrl(citation.source_uri)} target="_blank" rel="noreferrer">Mở nguồn ↗</a>}</blockquote>)}</details>}
                {groupFigures(message.response.figures).map(({ figure, callouts }) => <figure className="chat-figure" key={figure.figure_id}>
                  <a href={safeUrl(figure.image_url)} target="_blank" rel="noreferrer" title="Mở ảnh lớn"><img src={safeUrl(figure.image_url)} alt={`Hình ${figure.label}`} loading="lazy" /></a>
                  <figcaption><ul>{callouts.map(c => <li key={c.callout}><span className="callout-badge">{c.callout}</span>{c.callout_text}</li>)}</ul><small>Hình {figure.label} · theo hướng dẫn sử dụng</small></figcaption>
                </figure>)}
              </>}{message.role === 'user' && <span className="message-status">Đã nhập <Check size={11} /></span>}</div>
            </div>)}</div>
        </>}
        {loading && <p role="status" className="chat-loading">Đang tìm thông tin và soạn câu trả lời…</p>}
        {error && <p role="alert" className="chat-error">{error} Bạn có thể gửi lại câu hỏi.</p>}
        <div ref={end} />
      </div>

      <footer className="chat-footer">
        <form className="composer" onSubmit={event => { event.preventDefault(); send(input); }}>
          <label className="sr-only" htmlFor="chat-input">Nhập câu hỏi của bạn</label>
          <input ref={inputRef} id="chat-input" placeholder="Bạn muốn tìm hiểu điều gì?" value={input} onChange={event => setInput(event.target.value)} disabled={loading} maxLength={2000} autoComplete="off" />
          <button className="send-button" disabled={loading || !input.trim()} aria-label="Gửi tin nhắn"><Send size={17} /></button>
        </form>
        <div className="footer-note"><ShieldCheck size={12} /> Thông tin tham khảo · Kiểm tra nguồn trích dẫn</div>
      </footer>
    </section>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><Website Chat={Chat} /></React.StrictMode>);
