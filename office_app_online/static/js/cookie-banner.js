(() => {
    const banner = document.getElementById('cookieBanner');
    if (!banner) return;
    let choice = null;
    try { choice = localStorage.getItem('glagol-cookie-choice'); } catch (error) { choice = null; }
    if (choice) return;
    banner.hidden = false;
    banner.addEventListener('click', (event) => {
        const button = event.target.closest('[data-cookie-choice]');
        if (!button) return;
        try { localStorage.setItem('glagol-cookie-choice', button.dataset.cookieChoice); } catch (error) { /* private mode */ }
        banner.hidden = true;
    });
})();
