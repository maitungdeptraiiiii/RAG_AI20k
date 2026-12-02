import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App.tsx';
import DossierStudio from './DossierStudio.tsx';
import ImpactInbox from './ImpactInbox.tsx';
import { ImpactBanner } from './components/UserBar.tsx';
import { UserBar } from './components/UserBar.tsx';
import { fetchMe, goToLogin } from './live/auth.ts';
import type { Me } from './live/auth.ts';
import './index.css';

// #ho-so: soát hồ sơ nhiều văn bản; #anh-huong: hợp đồng của User bị luật mới ảnh hưởng; #w05 (link cũ): Admin chuyển sang trang /thay-doi-luat; còn lại: soát một hợp đồng.
// Chưa đăng nhập thì về /login; chưa biết người dùng là ai thì chưa dựng trang.
function Root() {
  const [hash, setHash] = useState(window.location.hash);
  const [me, setMe] = useState<Me | null>(null);
  useEffect(() => {
    const on = () => setHash(window.location.hash);
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  useEffect(() => {
    fetchMe().then((m) => (m ? setMe(m) : goToLogin())).catch(() => goToLogin());
  }, []);
  const exit = () => { window.location.hash = ''; };
  if (!me) return null;
  if (hash === '#w05' && me.role === 'admin') { window.location.replace('/thay-doi-luat'); return null; }
  return (
    <>
      <UserBar me={me} />
      {hash === '#anh-huong' ? (
        <ImpactInbox onExit={exit} />
      ) : hash === '#ho-so' ? (
        <DossierStudio onExit={exit} />
      ) : (
        <>
          {me.role === 'user' && <ImpactBanner />}
          <App role={me.role} />
        </>
      )}
    </>
  );
}

createRoot(document.getElementById('root')!).render(<Root />);
