// ============ Widget open/close ============
const widget = document.getElementById('chatWidget');
const bubble = document.getElementById('widgetBubble');
const panel = document.getElementById('widgetPanel');
const minimizeBtn = document.getElementById('widgetMinimize');

function openWidget() {
  widget.classList.add('is-open');
  panel.hidden = false;
  bubble.setAttribute('aria-expanded', 'true');
  // Focus the input shortly after the open animation starts
  setTimeout(() => document.getElementById('messageInput')?.focus(), 150);
}

function closeWidget() {
  widget.classList.remove('is-open');
  bubble.setAttribute('aria-expanded', 'false');
  // Wait for the closing transition to finish before hiding it fully
  setTimeout(() => { panel.hidden = true; }, 180);
}

bubble.addEventListener('click', () => {
  const isOpen = widget.classList.contains('is-open');
  isOpen ? closeWidget() : openWidget();
});

minimizeBtn.addEventListener('click', closeWidget);

// ============ Chat logic (same approach as the standalone page) ============
const chatWindow = document.getElementById('chatWindow');
const form = document.getElementById('composerForm');
const input = document.getElementById('messageInput');
const sendBtn = document.getElementById('sendBtn');

let history = [];

marked.setOptions({ breaks: true, gfm: true });

const mdRenderer = new marked.Renderer();
mdRenderer.table = (header, body) => {
  return `<div class="table-scroll"><table><thead>${header}</thead><tbody>${body}</tbody></table></div>`;
};
marked.use({ renderer: mdRenderer });

function renderMarkdown(text) {
  const rawHtml = marked.parse(text || '');
  return DOMPurify.sanitize(rawHtml);
}

function addMessage(role, text) {
  const isUser = role === 'user';

  const wrapper = document.createElement('div');
  wrapper.className = `msg msg-${isUser ? 'user' : 'bot'}`;

  const avatar = document.createElement('div');
  avatar.className = `avatar avatar-${isUser ? 'user' : 'bot'}`;
  avatar.setAttribute('aria-hidden', 'true');
  avatar.textContent = isUser ? 'You' : '+';

  const bubbleEl = document.createElement('div');
  bubbleEl.className = 'msg-bubble';

  if (isUser) {
    bubbleEl.textContent = text;
    wrapper.append(bubbleEl, avatar);
  } else {
    bubbleEl.innerHTML = renderMarkdown(text);
    wrapper.append(avatar, bubbleEl);
  }

  chatWindow.appendChild(wrapper);
  chatWindow.scrollTop = chatWindow.scrollHeight;
  return bubbleEl;
}

function addTypingIndicator() {
  const wrapper = document.createElement('div');
  wrapper.className = 'msg msg-bot';
  wrapper.id = 'typingIndicator';

  const avatar = document.createElement('div');
  avatar.className = 'avatar avatar-bot';
  avatar.textContent = '+';

  const bubbleEl = document.createElement('div');
  bubbleEl.className = 'msg-bubble typing';
  bubbleEl.innerHTML = '<span></span><span></span><span></span>';

  wrapper.append(avatar, bubbleEl);
  chatWindow.appendChild(wrapper);
  chatWindow.scrollTop = chatWindow.scrollHeight;
}

function removeTypingIndicator() {
  document.getElementById('typingIndicator')?.remove();
}

input.addEventListener('input', () => {
  input.style.height = 'auto';
  input.style.height = Math.min(input.scrollHeight, 100) + 'px';
});

input.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    form.requestSubmit();
  }
});

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const message = input.value.trim();
  if (!message) return;

  addMessage('user', message);
  input.value = '';
  input.style.height = 'auto';
  sendBtn.disabled = true;
  addTypingIndicator();

  try {
    const res = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, history }),
    });

    removeTypingIndicator();

    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      addMessage('bot', `⚠️ ${data.error || 'Something went wrong.'}`);
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();

    let fullReply = '';
    let sseBuffer = '';

    const botBubble = addMessage('bot', '');

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      sseBuffer += decoder.decode(value, { stream: true });

      const events = sseBuffer.split('\n\n');
      sseBuffer = events.pop();

      for (const rawEvent of events) {
        const line = rawEvent.trim();
        if (!line.startsWith('data: ')) continue;

        const jsonStr = line.slice('data: '.length);
        let payload;
        try {
          payload = JSON.parse(jsonStr);
        } catch {
          continue;
        }

        if (payload.error) {
          botBubble.innerHTML = renderMarkdown(`⚠️ ${payload.error}`);
          return;
        }

        if (payload.token) {
          fullReply += payload.token;
          botBubble.innerHTML = renderMarkdown(fullReply);
          chatWindow.scrollTop = chatWindow.scrollHeight;
        }

        if (payload.done) {
          history.push({ role: 'user', content: message });
          history.push({ role: 'assistant', content: fullReply });
        }
      }
    }

  } catch (err) {
    removeTypingIndicator();
    addMessage('bot', '⚠️ Could not reach the server. Is app.py running?');
  } finally {
    sendBtn.disabled = false;
    input.focus();
  }
});
