/* Embed once: <script src="https://YOUR-HOST/widget.js" defer></script> */
(() => {
  const script = document.currentScript;
  if (!script || document.getElementById('companion-widget')) return;
  const origin = new URL(script.src).origin;
  const host = document.createElement('div');
  host.id = 'companion-widget';
  document.body.append(host);
  const shadow = host.attachShadow({ mode: 'open' });
  shadow.innerHTML = `<style>
    button{position:fixed;bottom:22px;right:22px;border:0;border-radius:40px;padding:17px 22px;background:#175ee8;color:white;font:14px system-ui;cursor:pointer;box-shadow:0 8px 30px #175ee83b;z-index:2147483000}
    button:focus-visible,iframe:focus-visible{outline:3px solid #8eb9ff;outline-offset:3px}
    iframe{position:fixed;bottom:22px;right:22px;width:410px;height:min(760px,calc(100dvh - 44px));border:0;border-radius:24px;box-shadow:0 15px 70px #20304730;z-index:2147483001;background:#f7f9fc}
    [hidden]{display:none!important}
    @media(max-width:740px){iframe{inset:0;width:100%;height:100dvh;border-radius:0}}
  </style><button type="button" aria-label="Mở trợ lý VinFast" aria-expanded="false">Trò chuyện cùng mình ✦</button>`;
  const button = shadow.querySelector('button');
  let frame;
  function close() {
    if (frame) frame.hidden = true;
    button.hidden = false;
    button.setAttribute('aria-expanded', 'false');
    button.focus();
  }
  button.addEventListener('click', () => {
    if (!frame) {
      frame = document.createElement('iframe');
      frame.title = 'Trợ lý VinFast';
      frame.src = `${origin}/?view=widget`;
      shadow.append(frame);
    }
    frame.hidden = false;
    button.hidden = true;
    button.setAttribute('aria-expanded', 'true');
    frame.focus();
  });
  window.addEventListener('message', event => {
    if (frame && event.origin === origin && event.source === frame.contentWindow && event.data?.type === 'vinfast:close') close();
  });
})();
