(() => {
    const root = document.getElementById('staffBoard');
    if (!root) return;
    const columns = document.getElementById('boardColumns');
    const toast = document.getElementById('boardToast');
    const soundToggle = document.getElementById('soundToggle');
    let version = Number(root.dataset.version);
    let lastAlert = Number(root.dataset.lastAlert);
    let audio = null;
    let soundOn = false;
    try { soundOn = localStorage.getItem('glagol-board-sound') === 'on'; } catch (e) { soundOn = false; }

    function renderSound() {
        soundToggle.setAttribute('aria-pressed', String(soundOn));
        soundToggle.querySelector('i').className = soundOn ? 'bi bi-volume-up' : 'bi bi-volume-mute';
    }
    function beep() {
        if (!soundOn) return;
        audio = audio || new (window.AudioContext || window.webkitAudioContext)();
        [0, 0.18].forEach((offset, i) => {
            const osc = audio.createOscillator();
            const gain = audio.createGain();
            osc.frequency.value = i ? 1046 : 784;
            gain.gain.setValueAtTime(0.0001, audio.currentTime + offset);
            gain.gain.exponentialRampToValueAtTime(0.25, audio.currentTime + offset + 0.02);
            gain.gain.exponentialRampToValueAtTime(0.0001, audio.currentTime + offset + 0.16);
            osc.connect(gain).connect(audio.destination);
            osc.start(audio.currentTime + offset);
            osc.stop(audio.currentTime + offset + 0.18);
        });
    }
    soundToggle.addEventListener('click', () => {
        soundOn = !soundOn;
        try { localStorage.setItem('glagol-board-sound', soundOn ? 'on' : 'off'); } catch (e) { /* ignore */ }
        renderSound();
        if (soundOn) beep();
    });
    renderSound();

    function show(alerts) {
        toast.textContent = alerts.map((a) => `${a.label} #${a.order}`).join(' · ');
        toast.hidden = false;
        root.classList.add('is-flashing');
        setTimeout(() => { toast.hidden = true; root.classList.remove('is-flashing'); }, 8000);
    }
    async function refreshColumns() {
        const response = await fetch(root.dataset.fragmentUrl, { credentials: 'same-origin' });
        if (response.ok) columns.innerHTML = await response.text();
    }
    async function poll() {
        if (document.hidden) return;
        try {
            const response = await fetch(`${root.dataset.stateUrl}?since=${lastAlert}`, { credentials: 'same-origin' });
            if (!response.ok) return;
            const state = await response.json();
            if (state.alerts.length) {
                lastAlert = state.alerts[state.alerts.length - 1].id;
                show(state.alerts);
                beep();
            }
            if (state.version !== version) {
                version = state.version;
                await refreshColumns();
            }
        } catch (e) { /* offline: try again next tick */ }
    }
    setInterval(poll, 10000);
    document.addEventListener('visibilitychange', poll);
    const clock = document.getElementById('boardClock');
    const tick = () => { clock.textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); };
    tick(); setInterval(tick, 30000);
    fetch(root.dataset.readUrl, { method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({ order_csrf: root.dataset.csrf }) });
})();
