// Live preview of a rule / tip, using the same simple format as the server
// («## title», «- item», other lines are paragraphs).
(function () {
    const title = document.getElementById('title');
    const description = document.getElementById('summary');
    const content = document.getElementById('content');
    const language = document.getElementById('language');
    const sheet = document.querySelector('.preview-sheet');
    const escape = function (text) {
        return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    };

    function render(text) {
        let html = '', items = [];
        const closeList = function () {
            if (items.length) {
                html += '<ul>' + items.map(function (item) { return '<li>' + item + '</li>'; }).join('') + '</ul>';
                items = [];
            }
        };
        text.split('\n').forEach(function (raw) {
            const line = raw.trim();
            if (line.startsWith('- ')) {
                items.push(escape(line.slice(2)));
                return;
            }
            closeList();
            if (line.startsWith('## ')) {
                html += '<h4>' + escape(line.slice(3)) + '</h4>';
            } else if (line) {
                html += '<p>' + escape(line) + '</p>';
            }
        });
        closeList();
        return html || '<p class="pv-empty">الشرح هيظهر هنا وانت بتكتب…</p>';
    }

    function update() {
        document.getElementById('pvTitle').textContent = title.value || 'عنوان القاعدة';
        document.getElementById('pvDesc').textContent = description.value || 'الملخص';
        document.getElementById('pvBody').innerHTML = render(content.value);
        sheet.dir = language.value === 'ar' ? 'rtl' : 'ltr';   // only Arabic is right-to-left
    }
    [title, description, content, language].forEach(function (field) { field.addEventListener('input', update); });
    update();
})();
