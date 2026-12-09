(() => {
    const form = document.getElementById('assistantForm');
    if (!form || !window.ReadableStream) return;
    const box = document.getElementById('assistantAnswer');
    const cards = box.querySelector('[data-assistant-cards]');
    const words = box.querySelector('[data-assistant-words]');
    const note = box.querySelector('[data-assistant-note]');
    const button = form.querySelector('button');

    const element = (tag, className, text) => {
        const node = document.createElement(tag);
        if (className) node.className = className;
        node.textContent = text;          // never HTML: the text may come from the model
        return node;
    };
    const show = (event) => {
        if (event.type === 'services') {
            note.textContent = event.note;
            event.items.forEach((item) => {
                const card = element('a', 'assistant-card', '');
                card.href = item.url;
                card.append(element('strong', '', item.name), element('span', '', item.text), element('b', '', item.price));
                cards.append(card);
            });
        } else if (event.type === 'text') {
            words.hidden = false;
            words.append(event.text);
        }
    };

    form.addEventListener('submit', async (submit) => {
        submit.preventDefault();
        button.disabled = true;
        box.hidden = false;
        box.setAttribute('aria-busy', 'true');
        cards.replaceChildren();
        words.replaceChildren();
        words.hidden = true;
        note.textContent = '';
        try {
            const response = await fetch(form.dataset.ask, {
                method: 'POST', body: new FormData(form), headers: { Accept: 'application/json' },
            });
            if (!response.ok) {
                const problem = await response.json().catch(() => ({}));
                note.textContent = problem.message || form.dataset.error;
                return;
            }
            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let rest = '';
            for (;;) {
                const { done, value } = await reader.read();
                rest += decoder.decode(value || new Uint8Array(), { stream: !done });
                const lines = rest.split('\n');
                rest = lines.pop();
                lines.filter(Boolean).forEach((line) => show(JSON.parse(line)));
                if (done) break;
            }
        } catch {
            if (!cards.children.length) note.textContent = form.dataset.error;
        } finally {
            button.disabled = false;
            box.removeAttribute('aria-busy');
        }
    });
})();
