// Trang "Thay đổi luật" (/thay-doi-luat): trình bày demo W05, vào từ menu trang chính. Tông theo ui/review.html.
import { createRoot } from 'react-dom/client';
import ChangeDesk from './ChangeDesk.tsx';
import './w05.css';

createRoot(document.getElementById('root')!).render(<ChangeDesk />);
