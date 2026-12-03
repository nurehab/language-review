// Request form: the text box follows the chosen language's direction (only Arabic is right-to-left).
(function () {
    const box = document.getElementById('content');
    document.querySelectorAll('input[name="language"]').forEach(function (radio) {
        radio.addEventListener('change', function () {
            box.dir = radio.value === 'ar' ? 'rtl' : 'ltr';
        });
    });
})();
