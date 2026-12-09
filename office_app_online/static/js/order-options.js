(() => {
    function sync(select) {
        const form = select.closest('form');
        const option = select.selectedOptions[0];
        const kind = (option && option.dataset.kind) || '';
        form.querySelectorAll('[data-kinds]').forEach((block) => {
            const visible = kind !== '' && block.dataset.kinds.split(' ').includes(kind);
            block.hidden = !visible;
            block.querySelectorAll('input, select, textarea').forEach((field) => { field.disabled = !visible; });
        });
    }
    document.querySelectorAll('select[data-kind-source]').forEach((select) => {
        select.addEventListener('change', () => sync(select));
        sync(select);
    });
    window.officeSyncOptions = sync;
})();
