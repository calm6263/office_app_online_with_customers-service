(() => {
    const meta = document.querySelector('meta[name="csrf-token"]');
    if (!meta || !window.fetch) return;
    const token = meta.content;
    const original = window.fetch.bind(window);
    window.fetch = (input, init = {}) => {
        const method = (init.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
        const url = new URL(input instanceof Request ? input.url : input, window.location.href);
        if (method !== 'GET' && method !== 'HEAD' && url.origin === window.location.origin) {
            const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined));
            headers.set('X-CSRF-Token', token);
            init = { ...init, headers, credentials: init.credentials || 'same-origin' };
        }
        return original(input, init);
    };
})();
