import { useEffect, useState, type ComponentType } from 'react';
import { ArrowRight, CarFront, Compass, GitCompareArrows, Menu, MessageCircle, ShieldCheck, Sparkles, X } from 'lucide-react';

type Page = 'home' | 'vehicles' | 'compare' | 'consult';
const links: { id: Page; label: string }[] = [
  { id: 'home', label: 'Trang chủ' }, { id: 'vehicles', label: 'Khám phá xe' },
  { id: 'compare', label: 'So sánh' }, { id: 'consult', label: 'Tư vấn' },
];
function currentPage(): Page {
  const hash = window.location.hash.slice(1);
  return links.some(link => link.id === hash) ? hash as Page : 'home';
}

export function Website({ Chat }: { Chat: ComponentType<{ mode?: 'widget' | 'page' | 'embed'; onClose: () => void }> }) {
  const embedded = new URLSearchParams(window.location.search).get('view') === 'widget';
  const [page, setPage] = useState<Page>(currentPage);
  const [chatOpen, setChatOpen] = useState(false);
  const [mobileMenu, setMobileMenu] = useState(false);
  const [category, setCategory] = useState('all');
  const [needs, setNeeds] = useState(false);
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
      {page === 'vehicles' && <section className="inner-page"><span className="eyebrow">KHÔNG GIAN KHÁM PHÁ</span><h1>Tìm hiểu chiếc xe<br /><span>bạn quan tâm.</span></h1><p className="page-description">Chọn dòng xe để bắt đầu khám phá.</p><div className="filter-tabs" role="group" aria-label="Loại xe">{[['all', 'Tất cả'], ['car', 'Ô tô điện'], ['scooter', 'Xe máy điện']].map(([value, label]) => <button key={value} aria-pressed={category === value} onClick={() => setCategory(value)}>{label}</button>)}</div><div className="empty-state"><CarFront size={45} strokeWidth={1} /><h2>{category === 'car' ? 'Ô tô điện' : category === 'scooter' ? 'Xe máy điện' : 'Danh sách xe'} đang được cập nhật</h2><p>Thông số, hình ảnh và giá xe sẽ xuất hiện khi nguồn dữ liệu được kết nối.</p><a className="secondary-button" href="#consult">Khám phá giao diện tư vấn <ArrowRight size={16} /></a></div></section>}
      {page === 'compare' && <section className="inner-page"><span className="eyebrow">HIỂU RÕ TỪNG LỰA CHỌN</span><h1>Cạnh nhau để<br /><span>thấy khác biệt.</span></h1><p className="page-description">So sánh các mẫu xe theo cùng những tiêu chí bạn quan tâm.</p><div className="comparison-slots">{[1, 2, 3].map(number => <a href="#vehicles" className="compare-slot" key={number}><span>0{number}</span><CarFront size={40} strokeWidth={1} /><strong>Chọn xe để so sánh</strong><small>Danh mục xe chưa được kết nối</small><ArrowRight size={18} /></a>)}</div><p className="subtle-note">Bảng so sánh sẽ có dữ liệu sau khi danh mục xe sẵn sàng.</p></section>}
      {page === 'consult' && <section className="consult-page"><aside className="needs-panel"><span className="eyebrow">BẮT ĐẦU TỪ BẠN</span><h1>Hành trình nào<br /><span>đang chờ bạn?</span></h1><p>Chia sẻ nhu cầu để chuẩn bị cho bước tư vấn.</p><form onSubmit={event => { event.preventDefault(); setNeeds(true); }} onChange={() => setNeeds(false)}><label>Bạn quan tâm<select name="vehicleType"><option>Chưa quyết định</option><option>Ô tô điện</option><option>Xe máy điện</option></select></label><label>Mục đích sử dụng<select name="purpose"><option>Đi làm hằng ngày</option><option>Đi cùng gia đình</option><option>Kinh doanh dịch vụ</option><option>Nhu cầu khác</option></select></label><label>Ngân sách dự kiến<input name="budget" placeholder="Ví dụ: dưới 500 triệu đồng" maxLength={150} /></label><button className="primary-button" type="submit">Xem trạng thái tư vấn <ArrowRight size={17} /></button></form>{needs && <p role="status" className="needs-status">Bạn đã hoàn thành bước nhập nhu cầu trên giao diện. Chưa có dữ liệu để đề xuất xe; thông tin chưa được gửi hay lưu lên máy chủ.</p>}</aside><div className="consult-chat"><Chat mode="page" onClose={() => { window.location.hash = 'home'; }} /></div></section>}
    </main>
    <footer className="site-footer"><a className="site-brand" href="#home"><span className="brand-symbol">V</span> Companion</a><p>Giao diện dự án Team 4.1 · Chưa kết nối dữ liệu và backend.</p><a href="?view=widget" target="_blank" rel="noreferrer">Xem chế độ nhúng <ArrowRight size={13} /></a></footer>
    {page !== 'consult' && <><div hidden={!chatOpen}><Chat mode="widget" onClose={() => setChatOpen(false)} /></div>{!chatOpen && <button className="chat-launcher" onClick={() => setChatOpen(true)} aria-label="Mở trợ lý"><MessageCircle size={23} /><span>Trò chuyện cùng mình</span><Sparkles size={15} /></button>}</>}
  </div>;
}
