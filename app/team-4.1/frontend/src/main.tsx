import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ArrowDown, ArrowRight, CarFront, Check, ChevronLeft, Compass, Headphones, Menu, MessageCircle, Minus, RotateCcw, Send, ShieldCheck, Sparkles, CircleGauge, Wallet, X, ChartNoAxesCombined, GitCompareArrows } from 'lucide-react';
import './styles.css';
import { Website } from './website';

const actions = [
  { title: 'Tư vấn chọn xe', description: 'Tìm chiếc xe dành cho bạn', icon: Compass, prompt: 'Tôi muốn được tư vấn chọn xe.' },
  { title: 'So sánh xe', description: 'Khám phá điểm khác biệt', icon: GitCompareArrows, prompt: 'Tôi muốn so sánh các mẫu xe.' },
  { title: 'Dự toán lăn bánh', description: 'Chủ động ngân sách', icon: Wallet, prompt: 'Tôi muốn dự toán chi phí lăn bánh.' },
  { title: 'Dự toán trả góp', description: 'Lên kế hoạch sở hữu xe', icon: ChartNoAxesCombined, prompt: 'Tôi muốn dự toán trả góp.' },
  { title: 'Đăng ký lái thử', description: 'Trải nghiệm trước khi chọn', icon: CircleGauge, prompt: 'Tôi muốn đăng ký lái thử.' },
  { title: 'Đăng ký tư vấn', description: 'Kết nối cùng tư vấn viên', icon: Headphones, prompt: 'Tôi muốn đăng ký tư vấn.' },
];
type Message = { role: 'user' | 'assistant'; text: string };

export function Chat({ mode = 'widget', onClose }: { mode?: 'widget' | 'page' | 'embed'; onClose: () => void }) {
  const [menu, setMenu] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const end = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [messages]);

  function send(text: string) {
    if (!text.trim()) return;
    setMessages(previous => [...previous,
      { role: 'user', text: text.trim() },
      { role: 'assistant', text: 'Mình đã ghi nhận yêu cầu của bạn. Đây là bản xem trước giao diện; tính năng này sẽ hoạt động khi kết nối dữ liệu và backend. Hiện chưa gửi thông tin hay tạo đăng ký nào.' },
    ]);
    setInput('');
    setMenu(false);
    inputRef.current?.focus();
  }
  function reset() { setMessages([]); setInput(''); setMenu(false); }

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
              <div><p>{message.text}</p>{message.role === 'user' && <span className="message-status">Đã nhập <Check size={11} /></span>}</div>
            </div>)}</div>
        </>}
        <div ref={end} />
      </div>

      <footer className="chat-footer">
        <form className="composer" onSubmit={event => { event.preventDefault(); send(input); }}>
          <label className="sr-only" htmlFor="chat-input">Nhập câu hỏi của bạn</label>
          <input ref={inputRef} id="chat-input" placeholder="Bạn muốn tìm hiểu điều gì?" value={input} onChange={event => setInput(event.target.value)} maxLength={2000} autoComplete="off" />
          <button className="send-button" disabled={!input.trim()} aria-label="Gửi tin nhắn"><Send size={17} /></button>
        </form>
        <div className="footer-note"><ShieldCheck size={12} /> Bản xem trước · Chưa kết nối backend</div>
      </footer>
    </section>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><Website Chat={Chat} /></React.StrictMode>);
