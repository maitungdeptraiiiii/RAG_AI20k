import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App.tsx';
import DossierStudio from './DossierStudio.tsx';
import './index.css';

// #ho-so: soát hồ sơ nhiều văn bản; #w05 (link cũ): chuyển sang trang /thay-doi-luat; còn lại: soát một hợp đồng.
function Root() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const on = () => setHash(window.location.hash);
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  const exit = () => { window.location.hash = ''; };
  if (hash === '#w05') { window.location.replace('/thay-doi-luat'); return null; }
  return hash === '#ho-so' ? <DossierStudio onExit={exit} /> : <App />;
}

createRoot(document.getElementById('root')!).render(<Root />);
