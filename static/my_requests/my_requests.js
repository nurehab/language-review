// «متابعة الطلبات»: switch between the corrected text, the changes and the original,
// and copy the corrected text.
document.querySelectorAll('[data-versions]').forEach(function (box) {
    const panes = box.querySelectorAll('[data-pane]');
    const tabs = box.querySelectorAll('[data-tab]');
    const legend = box.querySelector('[data-legend]');
    const edited = box.querySelector('[data-pane="edited"]').textContent;
    const original = box.querySelector('[data-pane="original"]').textContent;
    const changes = box.querySelector('[data-pane="changes"]');

    tabs.forEach(function (tab) {
        tab.addEventListener('click', function () {
            const name = tab.dataset.tab;
            if (name === 'changes' && !changes.dataset.ready) {
                changes.innerHTML = trackChanges(original, edited);
                changes.dataset.ready = '1';
            }
            tabs.forEach(function (t) { t.classList.toggle('active', t === tab); });
            panes.forEach(function (pane) { pane.hidden = pane.dataset.pane !== name; });
            legend.hidden = name !== 'changes';
        });
    });

    box.querySelector('[data-copy]').addEventListener('click', function (event) {
        const button = event.currentTarget;
        const done = function () {
            button.innerHTML = '<i class="fas fa-check"></i> اتنسخ';
            setTimeout(function () { button.innerHTML = '<i class="far fa-copy"></i> نسخ'; }, 1800);
        };
        if (navigator.clipboard) {
            navigator.clipboard.writeText(edited).then(done);
        }
    });
});
