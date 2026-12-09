(() => {
    document.addEventListener('click', (event) => {
        const confirmer = event.target.closest('[data-confirm]:not(form)');
        if (confirmer && !window.confirm(confirmer.dataset.confirm)) {
            event.preventDefault();
            event.stopImmediatePropagation();
            return;
        }
        if (event.target.closest('[data-print]')) { event.preventDefault(); window.print(); }
        if (event.target.closest('[data-close-window]')) { event.preventDefault(); window.close(); }
    }, true);
    document.addEventListener('submit', (event) => {
        const form = event.target;
        if (form.matches('form[data-confirm]') && !window.confirm(form.dataset.confirm)) event.preventDefault();
    }, true);
    document.addEventListener('change', (event) => {
        if (event.target.matches('[data-autosubmit]') && event.target.form) event.target.form.submit();
    });
})();
