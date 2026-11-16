import { useEffect, useState, type ComponentType } from 'react';
import { ArrowRight, CarFront, Compass, GitCompareArrows, Menu, MessageCircle, ShieldCheck, Sparkles, X } from 'lucide-react';

import { CatalogView } from './catalog-view';
import { AdminVehicles } from './admin-vehicles';
import { ChatPage } from './chat-page';

type Page = 'home' | 'vehicles' | 'compare' | 'consult' | 'admin' | 'chat';
const links: { id: Page; label: string }[] = [
  { id: 'home', label: 'Trang chủ' }, { id: 'vehicles', label: 'Khám phá xe' },
  { id: 'compare', label: 'So sánh' }, { id: 'consult', label: 'Tư vấn' },
];
function currentPage(): Page {
  const hash = window.location.hash.slice(1);
  if (hash === 'admin' || hash === 'chat') return hash;
  return links.some(link => link.id === hash) ? hash as Page : 'home';
}

export function Website({ Chat }: { Chat: ComponentType<{ mode?: 'widget' | 'page' | 'embed'; onClose: () => void; initialModel?: string }> }) {
  const embedded = new URLSearchParams(window.location.search).get('view') === 'widget';
  const [page, setPage] = useState<Page>(currentPage);
  const [chatOpen, setChatOpen] = useState(false);
  const [mobileMenu, setMobileMenu] = useState(false);
  const [consultModel, setConsultModel] = useState('');
  function consult(model: string) { setConsultModel(model); window.location.hash = 'consult'; }

  useEffect(() => {
    function navigate() { setPage(currentPage()); setMobileMenu(false); setChatOpen(false); window.scrollTo(0, 0); }
    window.addEventListener('hashchange', navigate);
    return () => window.removeEventListener('hashchange', navigate);
  }, []);
  useEffect(() => {
    function escape(event: KeyboardEvent) { if (event.key === 'Escape') { setChatOpen(false); setMobileMenu(false); } }
    window.addEventListener('keydown', escape);
    return () => window.removeEventListener('keydown', escape);
  }, []);
  if (embedded) return <Chat mode="embed" onClose={() => { if (window.parent !== window) window.parent.postMessage({ type: 'vinfast:close' }, '*'); }} />;
  if (page === 'chat') return <ChatPage />;

  return <div className="website">
    <header className="site-header">
      <a className="site-brand" href="#home"><span className="brand-symbol">V</span><span>VinFast<span className="brand-light"> Companion</span></span></a>
      <nav aria-label="Điều hướng chính" className={mobileMenu ? 'site-nav expanded' : 'site-nav'}>{links.map(link => <a key={link.id} href={`#${link.id}`} aria-current={page === link.id ? 'page' : undefined}>{link.label}</a>)}</nav>
      <span className="preview-pill">Bản xem trước</span>
      <button className="mobile-nav-button icon-button" aria-label="Menu điều hướng" aria-expanded={mobileMenu} onClick={() => setMobileMenu(!mobileMenu)}>{mobileMenu ? <X /> : <Menu />}</button>
    </header>
    <main className="site-main">
      {page === 'home' && <>
        <section className="site-hero">
          <div className="hero-copy"><span className="eyebrow">KHỞI ĐẦU HÀNH TRÌNH CỦA BẠN</span><h1>Chọn chiếc xe.<br /><span>Chọn cách bạn đi.</span></h1><p>Từ những câu hỏi đầu tiên đến lựa chọn phù hợp. Khám phá xe và trò chuyện cùng trợ lý, theo cách của bạn.</p><div className="hero-buttons"><a className="primary-button" href="#consult">Tìm xe phù hợp <ArrowRight size={18} /></a><a className="secondary-button" href="#vehicles">Khám phá xe</a></div><div className="hero-caption"><ShieldCheck size={15} /> Thông tin và đề xuất sẽ hiển thị khi dữ liệu sẵn sàng.</div></div>
          <div className="journey-visual" aria-hidden="true"><div className="orbit orbit-one" /><div className="orbit orbit-two" /><span className="visual-caption">YOUR NEXT JOURNEY</span><div className="vehicle-emblem"><CarFront size={118} strokeWidth={0.8} /></div><div className="floating-tag tag-top"><Compass size={18} /> Theo nhu cầu của bạn</div><div className="floating-tag tag-bottom"><Sparkles size={18} /> Khám phá cùng trợ lý</div><div className="visual-road" /><span className="visual-bottom">MỘT LỰA CHỌN. NHIỀU HÀNH TRÌNH.</span></div>
        </section>
        <section className="explore-section"><div className="section-heading"><div><span className="eyebrow">BẠN MUỐN BẮT ĐẦU TỪ ĐÂU?</span><h2>Mọi thứ cho lựa chọn tiếp theo.</h2></div><span className="section-aside">Dễ khám phá. Dễ tìm hiểu.</span></div><div className="feature-grid">{[
          { icon: CarFront, title: 'Khám phá xe', text: 'Một không gian để tìm hiểu các dòng xe và thông tin bạn quan tâm.', page: 'vehicles', number: '01' },
          { icon: GitCompareArrows, title: 'So sánh rõ ràng', text: 'Đặt các lựa chọn cạnh nhau để nhận ra điều phù hợp với bạn.', page: 'compare', number: '02' },
          { icon: MessageCircle, title: 'Tư vấn theo nhu cầu', text: 'Bắt đầu từ ngân sách, thói quen di chuyển và mong muốn của bạn.', page: 'consult', number: '03' },
        ].map(({ icon: Icon, ...item }) => <a className="feature-card" href={`#${item.page}`} key={item.page}><div className="feature-top"><Icon size={27} strokeWidth={1.5} /><span>{item.number}</span></div><h3>{item.title}</h3><p>{item.text}</p><span className="feature-link">Bắt đầu khám phá <ArrowRight size={16} /></span></a>)}</div></section>
        <section className="conversation-banner"><div><span className="eyebrow">CỨ HỎI, MÌNH LUÔN Ở ĐÂY</span><h2>Chưa biết bắt đầu từ đâu?</h2><p>Mở trợ lý để khám phá các chức năng tư vấn.</p></div><button className="primary-button" onClick={() => setChatOpen(true)}><MessageCircle size={18} /> Trò chuyện ngay</button></section>
      </>}
      {page === 'vehicles' && <section className="inner-page"><span className="eyebrow">KHÔNG GIAN KHÁM PHÁ</span><h1>Tìm hiểu chiếc xe<br /><span>bạn quan tâm.</span></h1><CatalogView compare={false} onConsult={consult} /></section>}
      {page === 'compare' && <section className="inner-page"><span className="eyebrow">HIỂU RÕ TỪNG LỰA CHỌN</span><h1>Cạnh nhau để<br /><span>thấy khác biệt.</span></h1><CatalogView compare onConsult={consult} /></section>}
      {page === 'consult' && <section className="consult-page"><aside className="needs-panel"><span className="eyebrow">BẮT ĐẦU TỪ BẠN</span><h1>Hành trình nào<br /><span>đang chờ bạn?</span></h1><p>Chọn mẫu xe trong khung chat và nhập câu hỏi của bạn. Trợ lý sẽ trả lời kèm nguồn tham khảo khi có thông tin phù hợp.</p><p className="subtle-note">Bạn có thể hỏi về hướng dẫn sử dụng, sạc pin, bảo hành hoặc địa điểm dịch vụ.</p></aside><div className="consult-chat"><Chat key={consultModel} initialModel={consultModel} mode="page" onClose={() => { window.location.hash = 'home'; }} /></div></section>}
      {page === 'admin' && <AdminVehicles />}
    </main>
    <footer className="site-footer"><a className="site-brand" href="#home"><span className="brand-symbol">V</span> Companion</a><p>Trợ lý VinFast · Team 4.1</p><a href="?view=widget" target="_blank" rel="noreferrer">Xem chế độ nhúng <ArrowRight size={13} /></a></footer>
    {page !== 'consult' && <><div hidden={!chatOpen}><Chat mode="widget" onClose={() => setChatOpen(false)} /></div>{!chatOpen && <button className="chat-launcher" onClick={() => setChatOpen(true)} aria-label="Mở trợ lý"><MessageCircle size={23} /><span>Trò chuyện cùng mình</span><Sparkles size={15} /></button>}</>}
  </div>;
}
