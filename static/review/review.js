// Review page. Reviewer: copy the original into the correction box and preview the changes.
// Read-only view (finished request or admin): show the changes between the original and the correction.
(function () {
    const originalBox = document.getElementById('original');
    if (!originalBox) {
        return;
    }
    const original = originalBox.textContent;

    const view = document.getElementById('diffView');
    if (view) {
        view.innerHTML = trackChanges(original, view.dataset.after);
        return;
    }

    const corrected = document.getElementById('corrected');
    const diff = document.getElementById('diff');
    const showDiff = document.getElementById('showDiff');
    if (!corrected) {
        return;
    }
    document.getElementById('useOriginal').addEventListener('click', function () {
        if (!corrected.value.trim() || confirm('هتستبدل اللي مكتوب في خانة التصحيح بالنص الأصلي. تكمّل؟')) {
            corrected.value = original;
            corrected.dispatchEvent(new Event('input'));
            corrected.focus();
        }
    });
    showDiff.addEventListener('click', function () {
        const open = diff.hidden;
        if (open) {
            diff.innerHTML = corrected.value.trim() ? trackChanges(original, corrected.value) : '<p class="diff-note">اكتب النص المصحح الأول.</p>';
        }
        diff.hidden = !open;
        corrected.hidden = open;
        showDiff.innerHTML = open ? '<i class="fas fa-pen"></i> ارجع للتصحيح' : '<i class="fas fa-code-branch"></i> شوف التعديلات';
    });
    // the browser can't focus a hidden required box, so go back to it before checking the form
    corrected.form.addEventListener('submit', function () {
        if (corrected.hidden) {
            showDiff.click();
        }
    }, true);
})();
