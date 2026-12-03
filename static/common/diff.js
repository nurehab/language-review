// Word-level "track changes": compares two texts and returns HTML where removed words are
// <del> (red) and added words are <ins> (green). Used by «متابعة الطلبات» and the reviewer page.
// Usage: element.innerHTML = trackChanges(before, after);
function trackChanges(before, after) {
    const MAX = 2500;
    const a = before.split(/(\s+)/).filter(Boolean);
    const b = after.split(/(\s+)/).filter(Boolean);
    const escape = function (text) {
        return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    };
    if (a.length > MAX || b.length > MAX) {
        return '<p class="diff-note">النص طويل قوي على المقارنة كلمة بكلمة، اقرأ النسختين من التبويبات.</p>';
    }
    // lengths of the longest common subsequence, filled from the end
    const n = a.length, m = b.length, width = m + 1;
    const table = new Uint16Array((n + 1) * (m + 1));
    for (let i = n - 1; i >= 0; i--) {
        for (let j = m - 1; j >= 0; j--) {
            table[i * width + j] = a[i] === b[j]
                ? table[(i + 1) * width + j + 1] + 1
                : Math.max(table[(i + 1) * width + j], table[i * width + j + 1]);
        }
    }
    let html = '', i = 0, j = 0;
    while (i < n && j < m) {
        if (a[i] === b[j]) {
            html += escape(a[i]); i++; j++;
        } else if (table[(i + 1) * width + j] >= table[i * width + j + 1]) {
            html += '<del>' + escape(a[i]) + '</del>'; i++;
        } else {
            html += /^\s+$/.test(b[j]) ? escape(b[j]) : '<ins>' + escape(b[j]) + '</ins>'; j++;
        }
    }
    while (i < n) { html += '<del>' + escape(a[i]) + '</del>'; i++; }
    while (j < m) { html += /^\s+$/.test(b[j]) ? escape(b[j]) : '<ins>' + escape(b[j]) + '</ins>'; j++; }
    // join neighbouring marks, then drop marks that only hold spaces
    return html.replace(/<\/del><del>/g, '').replace(/<\/ins>(\s*)<ins>/g, '$1')
        .replace(/<del>(\s+)<\/del>/g, '$1');
}
