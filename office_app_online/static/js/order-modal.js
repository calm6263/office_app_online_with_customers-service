(() => {
    const modalElement = document.getElementById('orderModal');
    if (!modalElement || !window.bootstrap) return;

    const modal = bootstrap.Modal.getOrCreateInstance(modalElement);
    const form = modalElement.querySelector('form');
    const service = modalElement.querySelector('#order-service');
    const languageFields = modalElement.querySelectorAll('.order-modal-languages');

    function syncLanguages() {
        const option = service.selectedOptions[0];
        const needsLanguages = option && option.dataset.translation === 'true';
        languageFields.forEach((field) => {
            field.hidden = !needsLanguages;
            field.querySelectorAll('input').forEach((input) => { input.disabled = !needsLanguages; });
        });
    }

    service.addEventListener('change', syncLanguages);

    const addressField = modalElement.querySelector('.order-modal-address');
    function syncAddress() {
        const choice = form.querySelector('input[name="delivery"]:checked');
        const needsAddress = choice && (choice.value === 'courier' || choice.value === 'mail');
        addressField.hidden = !needsAddress;
        const input = addressField.querySelector('input');
        input.disabled = !needsAddress;
        input.required = needsAddress;
    }
    form.querySelectorAll('input[name="delivery"]').forEach((radio) => radio.addEventListener('change', syncAddress));

    document.addEventListener('click', (event) => {
        const trigger = event.target.closest('[data-order-open]');
        if (!trigger) return;
        event.preventDefault();
        if (trigger.dataset.orderService) {
            service.value = trigger.dataset.orderService;
        }
        if (trigger.dataset.orderChannel) {
            const channel = form.querySelector(`input[name="contact_method"][value="${trigger.dataset.orderChannel}"]`);
            if (channel) channel.checked = true;
        }
        syncLanguages();
        syncAddress();
        if (window.officeSyncOptions) window.officeSyncOptions(service);
        modal.show();
    });

    form.addEventListener('submit', (event) => {
        for (const group of languageFields) {
            if (group.hidden) continue;
            const boxes = group.querySelectorAll('input');
            if (![...boxes].some((box) => box.checked)) {
                event.preventDefault();
                boxes[0].setCustomValidity(group.dataset.message || ' ');
                boxes[0].reportValidity();
                boxes.forEach((box) => box.addEventListener('change', () => boxes[0].setCustomValidity(''), { once: true }));
                return;
            }
        }
        const button = form.querySelector('button[type="submit"]');
        button.disabled = true;
    });

    const phone = modalElement.querySelector('#order-phone');
    if (phone) {
        phone.addEventListener('input', (event) => {
            // erasing is never re-formatted, otherwise ")" and "+7" come back and the field cannot be emptied
            if (event.inputType && event.inputType.startsWith('delete')) return;
            const raw = phone.value.trim();
            // a foreign number ("+1 …", "+49 …") is kept as typed; the server checks it
            if (raw.startsWith('+') && !raw.startsWith('+7')) return;
            let digits = phone.value.replace(/\D/g, '');
            if (!digits) { phone.value = ''; return; }
            if (digits[0] === '8') digits = '7' + digits.slice(1);
            if (digits[0] !== '7') digits = '7' + digits;
            digits = digits.slice(0, 11);
            const parts = [digits.slice(1, 4), digits.slice(4, 7), digits.slice(7, 9), digits.slice(9, 11)];
            let value = '+7';
            if (parts[0]) value += ` (${parts[0]}`;
            if (parts[0].length === 3) value += ')';
            if (parts[1]) value += ` ${parts[1]}`;
            if (parts[2]) value += `-${parts[2]}`;
            if (parts[3]) value += `-${parts[3]}`;
            phone.value = value;
        });
    }
})();
