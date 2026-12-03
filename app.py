"""منصة المراجعة اللغوية.

The user uploads a text and picks the review type (spelling, grammar, punctuation, style).
The admin is told about the new request and assigns a language reviewer. The reviewer sends the
corrected text back with notes on the changes, the user receives it and rates the review.
Users can also read and search «قواعد ونصائح لغوية».
The whole backend is in this file: settings, database, helpers and routes.

    python app.py      # creates database.db on the first run and starts the site

The admin account is created automatically:  admin@gmail.com / 12345
"""
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, g
from markupsafe import Markup, escape
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
from functools import wraps
import sqlite3
import secrets
import os
import re

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'language-review-change-this-secret-key')
DATABASE = os.environ.get('DATABASE_PATH', os.path.join(BASE_DIR, 'database.db'))

SITE = {'name': 'منصة المراجعة اللغوية', 'short_name': 'المراجعة اللغوية', 'tagline': 'نصّك سليم قبل ما يتنشر'}

ADMIN_EMAIL = 'admin@gmail.com'
ADMIN_PASSWORD = '12345'
DEMO_PASSWORD = '12345'        # password of the sample reviewers added on the first run
PASSWORD_MIN = 6
MAX_TEXT = 8000

ROLES = {'user': 'مستخدم', 'reviewer': 'مراجع لغوي', 'admin': 'مسؤول المنصة'}
# Languages the platform reviews. Add a new one here (code: Arabic name) and it shows up everywhere.
LANGUAGES = {'ar': 'العربية', 'en': 'الإنجليزية', 'de': 'الألمانية', 'fr': 'الفرنسية'}
NATIVE_NAMES = {'ar': 'عربي', 'en': 'English', 'de': 'Deutsch', 'fr': 'Français'}
RTL_LANGUAGES = {'ar'}
STATUSES = {'new': 'في انتظار مراجع', 'assigned': 'عند المراجع', 'done': 'تمت المراجعة'}
TYPE_ICONS = {
    'fa-spell-check': 'إملاء', 'fa-pen-fancy': 'نحو', 'fa-quote-right': 'ترقيم', 'fa-feather-alt': 'أسلوب',
    'fa-language': 'لغات', 'fa-book': 'كتاب', 'fa-graduation-cap': 'أكاديمي', 'fa-file-alt': 'مستند',
    'fa-search': 'تدقيق', 'fa-check-double': 'مراجعة', 'fa-highlighter': 'تمييز', 'fa-comment-dots': 'محادثة',
}
ARABIC_MONTHS = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو',
                 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر']

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

SCHEMA = '''
-- Users, language reviewers and the admin share one table; reviewers also have a specialty.
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'reviewer', 'admin')),
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    specialty TEXT,
    languages TEXT,                -- reviewers only: the languages they review, e.g. 'ar,en'
    created_at TEXT NOT NULL
);

-- Review types (the services the admin adds): spelling, grammar, punctuation, style...
CREATE TABLE IF NOT EXISTS review_types (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL,
    icon TEXT NOT NULL DEFAULT 'fa-spell-check',
    created_at TEXT NOT NULL
);

-- «طلب المراجعة»: the text a user uploads, and the reviewer's corrected version.
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type_id INTEGER NOT NULL REFERENCES review_types(id),
    reviewer_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'ar',
    content TEXT NOT NULL,
    notes TEXT,
    status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'assigned', 'done')),
    corrected TEXT,
    reviewer_notes TEXT,
    created_at TEXT NOT NULL,
    assigned_at TEXT,
    done_at TEXT
);

-- «التقييم»: one rating per finished request.
CREATE TABLE IF NOT EXISTS ratings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER NOT NULL UNIQUE REFERENCES requests(id) ON DELETE CASCADE,
    score INTEGER NOT NULL CHECK (score BETWEEN 1 AND 5),
    comment TEXT,
    created_at TEXT NOT NULL
);

-- «قواعد ونصائح لغوية», grouped by review type.
CREATE TABLE IF NOT EXISTS tips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type_id INTEGER NOT NULL REFERENCES review_types(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    content TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'ar',
    created_at TEXT NOT NULL
);
'''

# Added on the very first run so the site isn't empty.
SAMPLE_TYPES = [
    ('التدقيق الإملائي', 'fa-spell-check', 'تصحيح الهمزات والتاء المربوطة والألف اللينة وأخطاء الكتابة.'),
    ('التدقيق النحوي', 'fa-pen-fancy', 'ضبط الإعراب والتذكير والتأنيث والعدد وتركيب الجملة.'),
    ('علامات الترقيم', 'fa-quote-right', 'وضع الفاصلة والنقطة وعلامات الاستفهام والتنصيص في مكانها.'),
    ('تحسين الأسلوب والصياغة', 'fa-feather-alt', 'جمل أوضح وأقصر، وكلمات أدق، من غير ما المعنى يتغيّر.'),
]
# (name, email, specialty, languages)
SAMPLE_REVIEWERS = [
    ('أ. مريم الشافعي', 'mariam', 'التدقيق الإملائي والنحوي للأبحاث', 'ar'),
    ('أ. خالد عبد الحميد', 'khaled', 'النحو والصرف والمستندات الرسمية', 'ar'),
    ('أ. هبة يوسف', 'heba', 'تحسين الأسلوب ومحتوى المواقع', 'ar,en'),
    ('Mr. Omar Nabil', 'omar', 'English proofreading & academic style', 'en'),
    ('Frau Lena Weber', 'lena', 'Deutsches Lektorat für Studium und Beruf', 'de,en'),
    ('Mme Claire Martin', 'claire', 'Relecture et correction en français', 'fr,en'),
]
# (type index, language, title, summary, content)
SAMPLE_TIPS = [
    (0, 'ar', 'همزة الوصل وهمزة القطع', 'إزاي تفرّق بينهم في ثانية واحدة.',
     '## القاعدة\nهمزة القطع بتتنطق دايماً: أحمد، إسلام، أكرم.\nهمزة الوصل بتتنطق في أول الكلام بس: استخدام، انطلاق، اسم، ابن.\n\n'
     '## اختبار الواو\n- حط «و» قبل الكلمة.\n- لو الهمزة اتنطقت (وأكرم) يبقى قطع.\n- لو اختفت (واستخدام) يبقى وصل.\n\n## أخطاء شائعة\n- إستخدام ← استخدام\n- إنتظار ← انتظار\n- انشاء ← إنشاء'),
    (0, 'ar', 'التاء المربوطة والهاء', 'مدرسة ولا مدرسه؟ القاعدة السهلة.',
     '## الفرق\nالتاء المربوطة بتتنطق تاء لما تكمّل الكلام: «مدرسةُ البنات».\nالهاء بتفضل هاء دايماً: «كتابه» يعني الكتاب بتاعه.\n\n'
     '## جرّب\n- قول الكلمة وبعدها كلمة تانية.\n- لو نطقتها تاء فاكتبها «ة».\n- لو فضلت هاء فاكتبها «ه».'),
    (0, 'ar', 'الألف اللينة: ى أم ا؟', 'مستشفى، دعا، رمى… إمتى نكتب الياء.',
     '## في الأفعال الثلاثية\nرجّع الفعل للمضارع: لو بالياء (يرمي) اكتبها «رمى»، ولو بالواو (يدعو) اكتبها «دعا».\n\n'
     '## في الأسماء\n- فوق الثلاثة غالباً «ى»: مستشفى، مصطفى.\n- إلا لو قبلها ياء: دنيا، زوايا.\n\n## انتبه\n«إلى» و«على» و«حتى» بالياء، و«إذا» بالألف.'),
    (1, 'ar', 'العدد والمعدود', 'ثلاثة كتب وثلاث ورقات: ليه العدد بيعكس.',
     '## من 3 لـ 10\nالعدد بيخالف المعدود في التذكير والتأنيث:\n- ثلاثة طلاب (طالب مذكر ← العدد مؤنث).\n- ثلاث طالبات (طالبة مؤنث ← العدد مذكر).\n\n'
     '## 1 و 2\nبيوافقوا المعدود: طالب واحد، طالبة واحدة.\n\n## نصيحة\nلو مش متأكد اكتب الرقم بالأرقام في المستندات غير الرسمية.'),
    (1, 'ar', 'كان وأخواتها', 'الاسم مرفوع والخبر منصوب، بأمثلة من الحياة.',
     '## القاعدة\nكان وأخواتها بتدخل على الجملة الاسمية: المبتدأ يفضل مرفوع ويبقى اسمها، والخبر يتنصب.\n\n'
     '## أمثلة\n- كان الجوُّ جميلاً.\n- أصبح الطالبُ مجتهداً.\n- ليس الأمرُ سهلاً.\n\n## خطأ شائع\n«كان الطلاب حاضرون» ← الصح «كان الطلابُ حاضرين».'),
    (1, 'ar', 'الأسماء الخمسة', 'أبو، أخو، حمو، فو، ذو… بالواو ولا بالألف ولا بالياء؟',
     '## الإعراب\n- بالواو في الرفع: جاء أبوك.\n- بالألف في النصب: رأيت أباك.\n- بالياء في الجر: سلّمت على أبيك.\n\n'
     '## الشرط\nتكون مضافة لغير ياء المتكلم: «أبي» مبتدأ مرفوع بضمة مقدّرة.'),
    (2, 'ar', 'الفاصلة والنقطة', 'إمتى تقف بفاصلة وإمتى تقفل بنقطة.',
     '## الفاصلة (،)\n- بين الجمل القصيرة المرتبطة في المعنى.\n- بعد المنادى: يا محمد، تعال.\n- بين أنواع الشيء الواحد.\n\n'
     '## النقطة (.)\nفي آخر الجملة اللي معناها كمل.\n\n## انتبه\nالفاصلة العربية «،» مقلوبة، مش «,».'),
    (2, 'ar', 'علامة الاستفهام والتعجب والتنصيص', '؟ و! و« » في مكانهم الصح.',
     '## علامة الاستفهام (؟)\nبعد السؤال المباشر بس: هل حضرت؟\nمش بعد السؤال غير المباشر: سألته هل حضر.\n\n'
     '## علامة التعجب (!)\nبعد التعجب والدهشة: ما أجمل السماء!\n\n## علامتا التنصيص « »\nللكلام المنقول بنصّه.'),
    (2, 'en', 'The Oxford Comma', 'Should you put a comma before «and» in a list?',
     '## What it is\nThe comma before the last item: red, white, and blue.\n\n## Why use it\n- It removes confusion: «I thanked my parents, Ali, and Sara».\n'
     '- Many academic styles (APA, Chicago) require it.\n\n## Rule of thumb\nPick one style and use it everywhere in the same document.'),
    (3, 'ar', 'قصّر الجملة الطويلة', 'جملة واحدة = فكرة واحدة.',
     '## القاعدة\nلو الجملة فيها أكتر من «و» و«التي» و«حيث»، قسّمها.\n\n'
     '## مثال\nقبل: «قامت الشركة التي تأسست في 2010 والتي تعمل في التعليم بإطلاق منصة جديدة حيث تهدف إلى…»\n'
     'بعد: «تأسست الشركة سنة 2010 وتعمل في التعليم. أطلقت منصة جديدة هدفها…»\n\n## خطوات\n- حدّد الفكرة الأساسية.\n- شيل الكلمات الزيادة.\n- «قرّر» بدل «قام باتخاذ قرار».'),
    (3, 'ar', 'تجنّب التكرار والحشو', 'كلمات ممكن تشيلها والمعنى يفضل زي ما هو.',
     '## أمثلة للحشو\n- «عاد مرة أخرى» ← «عاد».\n- «في الوقت الحالي الآن» ← «الآن».\n- «بشكل سريع جداً جداً» ← «بسرعة».\n\n'
     '## نصيحة\nاقرأ النص بصوت عالي، وأي كلمة تحس إنها مالهاش لازمة شيلها.'),
    (3, 'en', 'Active vs Passive Voice', 'Make English sentences shorter and clearer.',
     '## The difference\n- Passive: The report was written by the team.\n- Active: The team wrote the report.\n\n'
     '## When to use active\nMost of the time: it is shorter and shows who did what.\n\n## When passive is fine\nWhen the doer is unknown or not important: «The results were recorded daily».'),
    (0, 'de', 'Groß- und Kleinschreibung', 'Nomen schreibt man groß – auch wenn sie aus Verben kommen.',
     '## Die Grundregel\nAlle Nomen (Substantive) schreibt man im Deutschen groß: der Tisch, die Freude, das Problem.\n\n'
     '## Achtung bei Nominalisierungen\n- beim Lesen, das Schreiben, etwas Gutes, nichts Neues.\n- Nach Artikel oder «beim», «zum», «etwas», «nichts» wird groß geschrieben.\n\n'
     '## Häufige Fehler\n- «am besten» bleibt klein.\n- Die Anrede «Sie» schreibt man groß, «du» meistens klein.'),
    (1, 'de', '«das» oder «dass»?', 'Der Ersatztest zeigt es in einer Sekunde.',
     '## Der Test\nKann man das Wort durch «dieses», «jenes» oder «welches» ersetzen? Dann schreibt man «das».\n'
     'Geht das nicht, ist es die Konjunktion «dass».\n\n## Beispiele\n- Das Buch, das ich lese, ist spannend. (welches)\n- Ich hoffe, dass du kommst. (Konjunktion)\n\n'
     '## Tipp\nNach Verben wie «hoffen», «glauben», «wissen» folgt fast immer «dass».'),
    (0, 'fr', 'Les accents : é, è, ê', 'Quel accent choisir ? Les règles les plus utiles.',
     '## L’accent aigu (é)\nSur le «e» fermé en fin de syllabe : été, préparer, café.\n\n'
     '## L’accent grave (è)\nSur le «e» ouvert devant une syllabe muette : père, mère, élève.\n'
     '- Il distingue aussi des mots : à / a, où / ou, là / la.\n\n'
     '## L’accent circonflexe (ê)\nSouvent la trace d’un «s» disparu : forêt (forest), fête (feste), hôpital (hospital).'),
    (1, 'fr', 'L’accord du participe passé', 'Avec «être» ou avec «avoir» : la règle simple.',
     '## Avec «être»\nLe participe s’accorde avec le sujet : Elles sont parties. Il est venu.\n\n'
     '## Avec «avoir»\nPas d’accord avec le sujet : Elles ont mangé.\n'
     '- Mais accord avec le complément d’objet direct placé avant : Les pommes que j’ai mangées.\n\n'
     '## Astuce\nPosez la question «quoi ?» après le verbe : si la réponse est avant, on accorde.'),
]


def get_db():
    """One connection per request, closed at the end of the request."""
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute('PRAGMA foreign_keys = ON')
    return g.db


@app.teardown_appcontext
def close_db(exception):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def query(sql, args=(), one=False):
    rows = get_db().execute(sql, args).fetchall()
    if one:
        return rows[0] if rows else None
    return rows


def execute(sql, args=()):
    db = get_db()
    cursor = db.execute(sql, args)
    db.commit()
    return cursor


def count(sql, args=()):
    return get_db().execute(sql, args).fetchone()[0]


def now_text():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def init_db():
    """Create the tables and the admin account. On the very first run also add sample types, reviewers and tips."""
    first_run = not os.path.exists(DATABASE)
    db = sqlite3.connect(DATABASE)
    db.executescript(SCHEMA)
    # databases made before reviewers had languages get the new column (old reviewers count as Arabic)
    if 'languages' not in [row[1] for row in db.execute('PRAGMA table_info(users)')]:
        db.execute('ALTER TABLE users ADD COLUMN languages TEXT')
        db.execute("UPDATE users SET languages = 'ar' WHERE role = 'reviewer'")
    if not db.execute('SELECT 1 FROM users WHERE email = ?', (ADMIN_EMAIL,)).fetchone():
        db.execute("INSERT INTO users (role, name, email, password_hash, created_at) VALUES ('admin', ?, ?, ?, ?)",
                   ('مسؤول المنصة', ADMIN_EMAIL, generate_password_hash(ADMIN_PASSWORD), now_text()))
    if first_run:
        type_ids = [db.execute('INSERT INTO review_types (name, icon, description, created_at) VALUES (?, ?, ?, ?)',
                               (name, icon, description, now_text())).lastrowid
                    for name, icon, description in SAMPLE_TYPES]
        password_hash = generate_password_hash(DEMO_PASSWORD)
        for name, email, specialty, languages in SAMPLE_REVIEWERS:
            db.execute('''INSERT INTO users (role, name, email, password_hash, specialty, languages, created_at)
                          VALUES ('reviewer', ?, ?, ?, ?, ?, ?)''',
                       (name, f'{email}@review.local', password_hash, specialty, languages, now_text()))
        for type_index, language, title, summary, content in SAMPLE_TIPS:
            db.execute('INSERT INTO tips (type_id, title, summary, content, language, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                       (type_ids[type_index], title, summary, content, language, now_text()))
    db.commit()
    db.close()


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def form_values(*keys):
    return {key: request.form.get(key, '').strip() for key in keys}


def flash_errors(errors):
    for message in errors:
        flash(message, 'error')


def word_count(text):
    return len(re.findall(r'\S+', text or ''))


def valid_email(email):
    return re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email or '') is not None


# ---------------------------------------------------------------------------
# Login, roles and CSRF
# ---------------------------------------------------------------------------

def current_user():
    if 'user' not in g:
        user_id = session.get('user_id')
        g.user = query('SELECT * FROM users WHERE id = ?', (user_id,), one=True) if user_id else None
    return g.user


def home_url(user):
    return {'admin': url_for('admin_dashboard'), 'reviewer': url_for('reviewer_dashboard')}.get(
        user['role'], url_for('my_requests'))


def login_required(*roles):
    """@login_required() for any logged-in account, or @login_required('admin') for some roles only."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            if user is None:
                flash('سجّل دخولك الأول عشان تكمّل.', 'error')
                return redirect(url_for('login', next=request.path))
            if roles and user['role'] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def csrf_token():
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(16)
    return session['csrf_token']


app.jinja_env.globals['csrf_token'] = csrf_token


@app.before_request
def check_csrf():
    if request.method == 'POST':
        token = session.get('csrf_token')
        if not token or request.form.get('csrf_token') != token:
            abort(400)


# ---------------------------------------------------------------------------
# Template filters and values
# ---------------------------------------------------------------------------

@app.template_filter('nice_date')
def nice_date(value):
    try:
        day = datetime.strptime((value or '')[:10], '%Y-%m-%d')
    except ValueError:
        return ''
    return f'{day.day} {ARABIC_MONTHS[day.month - 1]} {day.year}'


@app.template_filter('initials')
def initials(name):
    words = [word for word in (name or '').split() if not word.endswith('.')]
    return ''.join(word[0] for word in words[:2]) or '؟'


@app.template_filter('text_dir')
def text_dir(language):
    """Arabic text is right-to-left, the other languages left-to-right."""
    return 'rtl' if language in RTL_LANGUAGES else 'ltr'


@app.template_filter('lang_list')
def lang_list(codes):
    """'ar,en' → ['ar', 'en'] (only known languages)."""
    return [code for code in (codes or '').split(',') if code in LANGUAGES]


@app.template_filter('split_by_language')
def split_by_language(reviewers, language):
    """(reviewers who review this language, the others) — used when the admin assigns a request."""
    fits = [v for v in reviewers if language in lang_list(v['languages'])]
    return fits, [v for v in reviewers if v not in fits]


@app.template_filter('words')
def words_filter(text):
    return word_count(text)


@app.template_filter('read_minutes')
def read_minutes(text):
    return max(1, round(word_count(text) / 180))


@app.template_filter('rich')
def rich(text):
    """Turn the simple tip format into HTML: «## title», «- item» lines and paragraphs."""
    html, items = [], []

    def close_list():
        if items:
            html.append('<ul>' + ''.join(f'<li>{item}</li>' for item in items) + '</ul>')
            items.clear()

    for line in (text or '').splitlines():
        line = line.strip()
        if line.startswith('- '):
            items.append(escape(line[2:]))
            continue
        close_list()
        if line.startswith('## '):
            html.append(f'<h3>{escape(line[3:])}</h3>')
        elif line:
            html.append(f'<p>{escape(line)}</p>')
    close_list()
    return Markup(''.join(html))


@app.context_processor
def template_values():
    user = current_user()
    new_requests = count("SELECT COUNT(*) FROM requests WHERE status = 'new'") if user and user['role'] == 'admin' else 0
    waiting = (count("SELECT COUNT(*) FROM requests WHERE status = 'assigned' AND reviewer_id = ?", (user['id'],))
               if user and user['role'] == 'reviewer' else 0)
    return {'current_user': user, 'SITE': SITE, 'ROLES': ROLES, 'LANGUAGES': LANGUAGES, 'NATIVE_NAMES': NATIVE_NAMES, 'STATUSES': STATUSES,
            'TYPE_ICONS': TYPE_ICONS, 'year': datetime.now().year, 'new_requests': new_requests, 'waiting': waiting,
            'footer_types': query('SELECT id, name, icon FROM review_types ORDER BY id LIMIT 5')}


TYPES_SQL = '''SELECT t.*, (SELECT COUNT(*) FROM tips WHERE tips.type_id = t.id) AS tips_count,
                      (SELECT COUNT(*) FROM requests r WHERE r.type_id = t.id) AS requests_count
               FROM review_types t ORDER BY t.id'''
TIPS_SQL = '''SELECT tips.*, t.name AS type_name, t.icon AS type_icon
              FROM tips JOIN review_types t ON t.id = tips.type_id'''
REQUESTS_SQL = '''SELECT r.*, t.name AS type_name, t.icon AS type_icon, u.name AS user_name, u.email AS user_email,
                         v.name AS reviewer_name, v.specialty AS reviewer_specialty,
                         ra.score, ra.comment AS rating_comment
                  FROM requests r
                  JOIN review_types t ON t.id = r.type_id
                  JOIN users u ON u.id = r.user_id
                  LEFT JOIN users v ON v.id = r.reviewer_id
                  LEFT JOIN ratings ra ON ra.request_id = r.id'''
REVIEWERS_SQL = '''SELECT u.*,
                          (SELECT COUNT(*) FROM requests r WHERE r.reviewer_id = u.id AND r.status = 'done') AS done_count,
                          (SELECT COUNT(*) FROM requests r WHERE r.reviewer_id = u.id AND r.status = 'assigned') AS open_count,
                          (SELECT ROUND(AVG(ra.score), 1) FROM ratings ra JOIN requests r ON r.id = ra.request_id
                           WHERE r.reviewer_id = u.id) AS avg_score
                   FROM users u WHERE u.role = 'reviewer' ORDER BY u.id'''


def rating_summary():
    row = query('SELECT COUNT(*) AS total, ROUND(AVG(score), 1) AS average FROM ratings', one=True)
    return {'total': row['total'], 'average': row['average'] or 0}


# ---------------------------------------------------------------------------
# Public pages
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    return render_template(
        'index/index.html', types=query(TYPES_SQL), reviewers=query(REVIEWERS_SQL),
        tips=query(TIPS_SQL + ' ORDER BY tips.id DESC LIMIT 3'), rating=rating_summary(),
        ratings=query('''SELECT ra.*, u.name, t.name AS type_name FROM ratings ra
                         JOIN requests r ON r.id = ra.request_id JOIN users u ON u.id = r.user_id
                         JOIN review_types t ON t.id = r.type_id
                         WHERE ra.comment IS NOT NULL AND ra.comment != ''
                         ORDER BY ra.score DESC, ra.id DESC LIMIT 3'''),
        stats={'done': count("SELECT COUNT(*) FROM requests WHERE status = 'done'"),
               'reviewers': count("SELECT COUNT(*) FROM users WHERE role = 'reviewer'"),
               'tips': count('SELECT COUNT(*) FROM tips')},
    )


@app.route('/about')
def about():
    return render_template('about/about.html')


# ---------------------------------------------------------------------------
# Register and login
# ---------------------------------------------------------------------------

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user():
        return redirect(home_url(current_user()))
    form = form_values('name', 'email')
    if request.method == 'POST':
        password = request.form.get('password', '')
        errors = []
        if len(form['name']) < 3:
            errors.append('اكتب اسمك (3 حروف على الأقل).')
        if not valid_email(form['email']):
            errors.append('الإيميل مش صحيح.')
        elif query('SELECT 1 FROM users WHERE email = ?', (form['email'],), one=True):
            errors.append('الإيميل ده متسجّل قبل كده، جرّب تسجّل دخول.')
        if len(password) < PASSWORD_MIN:
            errors.append(f'كلمة المرور لازم تكون {PASSWORD_MIN} حروف على الأقل.')
        if password != request.form.get('confirm', ''):
            errors.append('كلمتين المرور مش زي بعض.')
        if errors:
            flash_errors(errors)
        else:
            cursor = execute('INSERT INTO users (name, email, password_hash, created_at) VALUES (?, ?, ?, ?)',
                             (form['name'], form['email'].lower(), generate_password_hash(password), now_text()))
            session.clear()
            session['user_id'] = cursor.lastrowid
            flash(f'أهلاً بيك يا {form["name"].split()[0]}! حسابك جاهز.', 'success')
            return redirect(url_for('new_request'))
    return render_template('register/register.html', form=form)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user():
        return redirect(home_url(current_user()))
    email = request.form.get('email', '').strip()
    if request.method == 'POST':
        user = query('SELECT * FROM users WHERE email = ?', (email,), one=True)
        if user and check_password_hash(user['password_hash'], request.form.get('password', '')):
            session.clear()
            session['user_id'] = user['id']
            flash(f'أهلاً بيك يا {initials_free(user["name"])}.', 'success')
            next_page = request.args.get('next', '')
            if user['role'] == 'user' and next_page.startswith('/') and not next_page.startswith('//'):
                return redirect(next_page)
            return redirect(home_url(user))
        flash('الإيميل أو كلمة المرور غلط.', 'error')
    return render_template('login/login.html', email=email)


@app.template_filter('initials_word')
def initials_free(name):
    """First real word of a name («أ. مريم الشافعي» → «مريم»)."""
    words = [word for word in (name or '').split() if not word.endswith('.')]
    return words[0] if words else name


@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    flash('سجّلت خروجك. نشوفك قريب.', 'success')
    return redirect(url_for('index'))


# ---------------------------------------------------------------------------
# «قواعد ونصائح لغوية»: read and search
# ---------------------------------------------------------------------------

@app.route('/tips')
@login_required()
def tips():
    q = request.args.get('q', '').strip()
    type_id = request.args.get('type', type=int)
    language = request.args.get('lang', '')
    sql, args = TIPS_SQL + ' WHERE 1 = 1', []
    if q:
        sql += ' AND (tips.title LIKE ? OR tips.summary LIKE ? OR tips.content LIKE ?)'
        args += [f'%{q}%'] * 3
    if type_id:
        sql += ' AND tips.type_id = ?'
        args.append(type_id)
    if language in LANGUAGES:
        sql += ' AND tips.language = ?'
        args.append(language)
    return render_template('tips/tips.html', tips=query(sql + ' ORDER BY tips.type_id, tips.id', args),
                           types=query(TYPES_SQL), q=q, type_id=type_id, language=language,
                           filtered=bool(q or type_id or language in LANGUAGES))


@app.route('/tips/<int:tip_id>')
@login_required()
def tip(tip_id):
    item = query(TIPS_SQL + ' WHERE tips.id = ?', (tip_id,), one=True) or abort(404)
    related = query(TIPS_SQL + ' WHERE tips.type_id = ? AND tips.id != ? ORDER BY tips.id LIMIT 3',
                    (item['type_id'], tip_id))
    return render_template('tip/tip.html', tip=item, related=related)


# ---------------------------------------------------------------------------
# User: request a review and follow the requests
# ---------------------------------------------------------------------------

@app.route('/request', methods=['GET', 'POST'])
@login_required('user')
def new_request():
    types = query(TYPES_SQL)
    form = form_values('type_id', 'title', 'language', 'content', 'notes')
    form['type_id'] = form['type_id'] or request.args.get('type', str(types[0]['id']) if types else '')
    if request.method == 'POST':
        errors = []
        if not query('SELECT 1 FROM review_types WHERE id = ?', (form['type_id'] or 0,), one=True):
            errors.append('اختار نوع المراجعة.')
        if len(form['title']) < 3:
            errors.append('اكتب عنوان للنص (3 حروف على الأقل).')
        if form['language'] not in LANGUAGES:
            errors.append('اختار لغة النص.')
        if word_count(form['content']) < 5:
            errors.append('النص قصير قوي، اكتب 5 كلمات على الأقل.')
        if len(form['content']) > MAX_TEXT:
            errors.append(f'النص أطول من {MAX_TEXT} حرف، قسّمه على أكتر من طلب.')
        if errors:
            flash_errors(errors)
        else:
            execute('''INSERT INTO requests (user_id, type_id, title, language, content, notes, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)''',
                    (current_user()['id'], int(form['type_id']), form['title'], form['language'],
                     form['content'], form['notes'][:500], now_text()))
            flash('اتبعت طلبك! المسؤول هيختارلك مراجع لغوي، وتقدر تتابع الطلب من هنا.', 'success')
            return redirect(url_for('my_requests'))
    return render_template('new_request/new_request.html', form=form, types=types)


@app.route('/my-requests')
@login_required('user')
def my_requests():
    items = query(REQUESTS_SQL + ' WHERE r.user_id = ? ORDER BY r.id DESC', (current_user()['id'],))
    counts = {key: sum(1 for item in items if item['status'] == key) for key in STATUSES}
    return render_template('my_requests/my_requests.html', requests=items, counts=counts)


def own_request(request_id):
    item = query('SELECT * FROM requests WHERE id = ? AND user_id = ?', (request_id, current_user()['id']), one=True)
    if not item:
        abort(404)
    return item


@app.route('/requests/<int:request_id>/delete', methods=['POST'])
@login_required('user')
def delete_request(request_id):
    item = own_request(request_id)
    if item['status'] != 'new':
        flash('الطلب اتسلّم لمراجع، مينفعش يتلغي دلوقتي.', 'error')
    else:
        execute('DELETE FROM requests WHERE id = ?', (request_id,))
        flash('اتلغى الطلب.', 'success')
    return redirect(url_for('my_requests'))


@app.route('/requests/<int:request_id>/rate', methods=['POST'])
@login_required('user')
def rate_request(request_id):
    item = own_request(request_id)
    score = request.form.get('score', type=int) or 0
    comment = request.form.get('comment', '').strip()[:500]
    if item['status'] != 'done':
        flash('تقدر تقيّم بعد ما المراجعة تخلص.', 'error')
    elif not 1 <= score <= 5:
        flash('اختار عدد النجوم.', 'error')
    elif query('SELECT 1 FROM ratings WHERE request_id = ?', (request_id,), one=True):
        execute('UPDATE ratings SET score = ?, comment = ?, created_at = ? WHERE request_id = ?',
                (score, comment, now_text(), request_id))
        flash('اتعدّل تقييمك.', 'success')
    else:
        execute('INSERT INTO ratings (request_id, score, comment, created_at) VALUES (?, ?, ?, ?)',
                (request_id, score, comment, now_text()))
        flash('شكراً على تقييمك! بيساعدنا نحسّن الخدمة.', 'success')
    return redirect(url_for('my_requests') + f'#r{request_id}')


# ---------------------------------------------------------------------------
# Language reviewer
# ---------------------------------------------------------------------------

@app.route('/reviewer')
@login_required('reviewer')
def reviewer_dashboard():
    me = current_user()
    items = query(REQUESTS_SQL + " WHERE r.reviewer_id = ? ORDER BY r.status = 'done', r.assigned_at", (me['id'],))
    stats = query(REVIEWERS_SQL.replace("WHERE u.role = 'reviewer'", 'WHERE u.id = ?'), (me['id'],), one=True)
    return render_template('reviewer_dashboard/reviewer_dashboard.html', requests=items, stats=stats)


@app.route('/review/<int:request_id>', methods=['GET', 'POST'])
@login_required('reviewer', 'admin')
def review(request_id):
    item = query(REQUESTS_SQL + ' WHERE r.id = ?', (request_id,), one=True) or abort(404)
    me = current_user()
    can_edit = me['role'] == 'reviewer' and item['reviewer_id'] == me['id']
    if me['role'] == 'reviewer' and item['reviewer_id'] != me['id']:
        abort(403)
    if request.method == 'POST':
        if not can_edit:
            abort(403)
        form = form_values('corrected', 'reviewer_notes')
        if word_count(form['corrected']) < 1:
            flash('اكتب النص بعد التصحيح.', 'error')
        elif len(form['reviewer_notes']) < 5:
            flash('اكتب ملاحظاتك عن التعديلات علشان صاحب النص يتعلّم منها (5 حروف على الأقل).', 'error')
        else:
            execute("UPDATE requests SET corrected = ?, reviewer_notes = ?, status = 'done', done_at = ? WHERE id = ?",
                    (form['corrected'][:12000], form['reviewer_notes'][:1500], now_text(), request_id))
            flash('اتسلّم النص المصحح لصاحبه. شغل عظيم!', 'success')
            return redirect(url_for('reviewer_dashboard'))
        item = dict(item, **form)
    return render_template('review/review.html', item=item, can_edit=can_edit)


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------

@app.route('/admin')
@login_required('admin')
def admin_dashboard():
    counts = {key: count('SELECT COUNT(*) FROM requests WHERE status = ?', (key,)) for key in STATUSES}
    return render_template(
        'admin_dashboard/admin_dashboard.html', counts=counts, rating=rating_summary(),
        reviewers=query(REVIEWERS_SQL),
        latest_new=query(REQUESTS_SQL + " WHERE r.status = 'new' ORDER BY r.id LIMIT 5"),
        latest_ratings=query('''SELECT ra.*, r.title, u.name, v.name AS reviewer_name FROM ratings ra
                                JOIN requests r ON r.id = ra.request_id JOIN users u ON u.id = r.user_id
                                LEFT JOIN users v ON v.id = r.reviewer_id ORDER BY ra.id DESC LIMIT 4'''),
        stats={'users': count("SELECT COUNT(*) FROM users WHERE role = 'user'"),
               'types': count('SELECT COUNT(*) FROM review_types'), 'tips': count('SELECT COUNT(*) FROM tips')},
    )


@app.route('/admin/requests')
@login_required('admin')
def admin_requests():
    status = request.args.get('status', '')
    sql, args = REQUESTS_SQL, []
    if status in STATUSES:
        sql += ' WHERE r.status = ?'
        args.append(status)
    counts = {key: count('SELECT COUNT(*) FROM requests WHERE status = ?', (key,)) for key in STATUSES}
    return render_template('admin_requests/admin_requests.html', requests=query(sql + ' ORDER BY r.id DESC', args),
                           reviewers=query(REVIEWERS_SQL), status=status, counts=counts, total=sum(counts.values()))


@app.route('/admin/requests/<int:request_id>/assign', methods=['POST'])
@login_required('admin')
def admin_assign(request_id):
    item = query('SELECT * FROM requests WHERE id = ?', (request_id,), one=True) or abort(404)
    reviewer = query("SELECT * FROM users WHERE id = ? AND role = 'reviewer'",
                     (request.form.get('reviewer_id', type=int) or 0,), one=True)
    if item['status'] == 'done':
        flash('الطلب ده خلص، مينفعش يتغيّر مراجعه.', 'error')
    elif not reviewer:
        flash('اختار مراجع لغوي.', 'error')
    else:
        execute("UPDATE requests SET reviewer_id = ?, status = 'assigned', assigned_at = ? WHERE id = ?",
                (reviewer['id'], now_text(), request_id))
        flash(f'اتسلّم «{item["title"]}» لـ {reviewer["name"]}.', 'success')
    back = request.form.get('back', '')
    return redirect(back if back.startswith('/') and not back.startswith('//') else url_for('admin_requests'))


@app.route('/admin/requests/<int:request_id>/delete', methods=['POST'])
@login_required('admin')
def admin_request_delete(request_id):
    item = query('SELECT * FROM requests WHERE id = ?', (request_id,), one=True) or abort(404)
    execute('DELETE FROM requests WHERE id = ?', (request_id,))
    flash(f'اتحذف طلب «{item["title"]}».', 'success')
    return redirect(url_for('admin_requests'))


def check_reviewer(form, password, editing=None):
    errors = []
    if len(form['name']) < 3:
        errors.append('اكتب اسم المراجع (3 حروف على الأقل).')
    if not valid_email(form['email']):
        errors.append('الإيميل مش صحيح.')
    elif query('SELECT 1 FROM users WHERE email = ? AND id != ?', (form['email'], editing['id'] if editing else 0), one=True):
        errors.append('الإيميل ده مستخدم في حساب تاني.')
    if len(form['specialty']) < 3:
        errors.append('اكتب تخصص المراجع.')
    if not form['languages']:
        errors.append('اختار لغة واحدة على الأقل المراجع بيراجعها.')
    if (password or not editing) and len(password) < PASSWORD_MIN:
        errors.append(f'كلمة المرور لازم تكون {PASSWORD_MIN} حروف على الأقل.')
    return errors


@app.route('/admin/reviewers', methods=['GET', 'POST'])
@login_required('admin')
def admin_reviewers():
    editing_id = request.form.get('reviewer_id', type=int) or request.args.get('edit', type=int)
    editing = query("SELECT * FROM users WHERE id = ? AND role = 'reviewer'", (editing_id or 0,), one=True)
    form = form_values('name', 'email', 'specialty')
    form['languages'] = ','.join(code for code in LANGUAGES if code in request.form.getlist('languages'))
    if request.method == 'POST':
        password = request.form.get('password', '')
        errors = check_reviewer(form, password, editing)
        if errors:
            flash_errors(errors)
        elif editing:
            execute('UPDATE users SET name = ?, email = ?, specialty = ?, languages = ? WHERE id = ?',
                    (form['name'], form['email'].lower(), form['specialty'], form['languages'], editing['id']))
            if password:
                execute('UPDATE users SET password_hash = ? WHERE id = ?', (generate_password_hash(password), editing['id']))
            flash('اتعدّلت بيانات المراجع.', 'success')
            return redirect(url_for('admin_reviewers'))
        else:
            execute('''INSERT INTO users (role, name, email, password_hash, specialty, languages, created_at)
                       VALUES ('reviewer', ?, ?, ?, ?, ?, ?)''',
                    (form['name'], form['email'].lower(), generate_password_hash(password), form['specialty'],
                     form['languages'], now_text()))
            flash(f'اتضاف {form["name"]}، ويقدر يدخل بإيميله وكلمة المرور اللي كتبتها.', 'success')
            return redirect(url_for('admin_reviewers'))
    elif editing:
        form = {'name': editing['name'], 'email': editing['email'], 'specialty': editing['specialty'] or '',
                'languages': editing['languages'] or ''}
    else:
        form['languages'] = form['languages'] or 'ar'
    return render_template('admin_reviewers/admin_reviewers.html', reviewers=query(REVIEWERS_SQL), form=form, editing=editing)


@app.route('/admin/reviewers/<int:reviewer_id>/delete', methods=['POST'])
@login_required('admin')
def admin_reviewer_delete(reviewer_id):
    reviewer = query("SELECT * FROM users WHERE id = ? AND role = 'reviewer'", (reviewer_id,), one=True) or abort(404)
    # requests he hadn't finished go back to «في انتظار مراجع»; finished ones stay with no reviewer name
    execute("UPDATE requests SET status = 'new', reviewer_id = NULL, assigned_at = NULL "
            "WHERE reviewer_id = ? AND status = 'assigned'", (reviewer_id,))
    execute('DELETE FROM users WHERE id = ?', (reviewer_id,))
    flash(f'اتحذف {reviewer["name"]}، وطلباته اللي ما خلصتش رجعت «في انتظار مراجع».', 'success')
    return redirect(url_for('admin_reviewers'))


@app.route('/admin/types', methods=['GET', 'POST'])
@login_required('admin')
def admin_types():
    editing_id = request.form.get('type_id', type=int) or request.args.get('edit', type=int)
    editing = query('SELECT * FROM review_types WHERE id = ?', (editing_id or 0,), one=True)
    form = form_values('name', 'description', 'icon')
    if request.method == 'POST':
        errors = []
        if len(form['name']) < 3:
            errors.append('اكتب اسم نوع المراجعة (3 حروف على الأقل).')
        elif query('SELECT 1 FROM review_types WHERE name = ? AND id != ?', (form['name'], editing['id'] if editing else 0), one=True):
            errors.append('في نوع مراجعة بنفس الاسم.')
        if len(form['description']) < 10:
            errors.append('اكتب وصف (10 حروف على الأقل).')
        if form['icon'] not in TYPE_ICONS:
            form['icon'] = 'fa-spell-check'
        if errors:
            flash_errors(errors)
        elif editing:
            execute('UPDATE review_types SET name = ?, description = ?, icon = ? WHERE id = ?',
                    (form['name'], form['description'], form['icon'], editing['id']))
            flash('اتعدّل نوع المراجعة.', 'success')
            return redirect(url_for('admin_types'))
        else:
            execute('INSERT INTO review_types (name, description, icon, created_at) VALUES (?, ?, ?, ?)',
                    (form['name'], form['description'], form['icon'], now_text()))
            flash('اتضاف نوع المراجعة وظهر للمستخدمين في طلب المراجعة.', 'success')
            return redirect(url_for('admin_types'))
    elif editing:
        form = {'name': editing['name'], 'description': editing['description'], 'icon': editing['icon']}
    return render_template('admin_types/admin_types.html', types=query(TYPES_SQL), form=form, editing=editing)


@app.route('/admin/types/<int:type_id>/delete', methods=['POST'])
@login_required('admin')
def admin_type_delete(type_id):
    item = query('SELECT * FROM review_types WHERE id = ?', (type_id,), one=True) or abort(404)
    used = count('SELECT COUNT(*) FROM requests WHERE type_id = ?', (type_id,))
    if used:
        flash(f'مينفعش تحذف «{item["name"]}» لأن فيه {used} طلب مراجعة عليه. عدّل اسمه بدل الحذف.', 'error')
    else:
        execute('DELETE FROM review_types WHERE id = ?', (type_id,))      # its tips go with it
        flash(f'اتحذف «{item["name"]}» والقواعد اللي تحته.', 'success')
    return redirect(url_for('admin_types'))


@app.route('/admin/tips')
@login_required('admin')
def admin_tips():
    type_id = request.args.get('type', type=int)
    sql, args = TIPS_SQL, []
    if type_id:
        sql += ' WHERE tips.type_id = ?'
        args.append(type_id)
    return render_template('admin_tips/admin_tips.html', tips=query(sql + ' ORDER BY tips.id DESC', args),
                           types=query(TYPES_SQL), type_id=type_id)


@app.route('/admin/tips/new', methods=['GET', 'POST'])
@app.route('/admin/tips/<int:tip_id>/edit', methods=['GET', 'POST'])
@login_required('admin')
def admin_tip_form(tip_id=None):
    editing = query('SELECT * FROM tips WHERE id = ?', (tip_id,), one=True) if tip_id else None
    if tip_id and not editing:
        abort(404)
    types = query(TYPES_SQL)
    if not types:
        flash('ضيف نوع مراجعة الأول، وبعدين ضيف القواعد تحته.', 'error')
        return redirect(url_for('admin_types'))
    form = form_values('type_id', 'title', 'summary', 'content', 'language')
    if request.method == 'POST':
        errors = []
        if not query('SELECT 1 FROM review_types WHERE id = ?', (form['type_id'] or 0,), one=True):
            errors.append('اختار نوع المراجعة.')
        if len(form['title']) < 3:
            errors.append('اكتب عنوان القاعدة (3 حروف على الأقل).')
        if len(form['summary']) < 5:
            errors.append('اكتب ملخص قصير (5 حروف على الأقل).')
        if word_count(form['content']) < 5:
            errors.append('اكتب الشرح (5 كلمات على الأقل).')
        if form['language'] not in LANGUAGES:
            errors.append('اختار اللغة.')
        if errors:
            flash_errors(errors)
        else:
            values = (int(form['type_id']), form['title'], form['summary'], form['content'], form['language'])
            if editing:
                execute('UPDATE tips SET type_id = ?, title = ?, summary = ?, content = ?, language = ? WHERE id = ?',
                        values + (editing['id'],))
                flash('اتعدّلت القاعدة.', 'success')
            else:
                execute('INSERT INTO tips (type_id, title, summary, content, language, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                        values + (now_text(),))
                flash('اتضافت القاعدة وظهرت للمستخدمين.', 'success')
            return redirect(url_for('admin_tips'))
    elif editing:
        form = {key: str(editing[key]) for key in ('type_id', 'title', 'summary', 'content', 'language')}
    else:
        form['type_id'], form['language'] = request.args.get('type', ''), 'ar'
    return render_template('admin_tip_form/admin_tip_form.html', form=form, editing=editing, types=types)


@app.route('/admin/tips/<int:tip_id>/delete', methods=['POST'])
@login_required('admin')
def admin_tip_delete(tip_id):
    item = query('SELECT * FROM tips WHERE id = ?', (tip_id,), one=True) or abort(404)
    execute('DELETE FROM tips WHERE id = ?', (tip_id,))
    flash(f'اتحذفت «{item["title"]}».', 'success')
    return redirect(url_for('admin_tips'))


@app.route('/admin/users')
@login_required('admin')
def admin_users():
    users = query('''SELECT u.*, (SELECT COUNT(*) FROM requests r WHERE r.user_id = u.id) AS requests_count,
                            (SELECT COUNT(*) FROM requests r JOIN ratings ra ON ra.request_id = r.id
                             WHERE r.user_id = u.id) AS ratings_count
                     FROM users u WHERE u.role = 'user' ORDER BY u.id DESC''')
    return render_template('admin_users/admin_users.html', users=users)


@app.route('/admin/users/<int:user_id>/delete', methods=['POST'])
@login_required('admin')
def admin_user_delete(user_id):
    user = query("SELECT * FROM users WHERE id = ? AND role = 'user'", (user_id,), one=True) or abort(404)
    execute('DELETE FROM users WHERE id = ?', (user_id,))       # their requests and ratings go with them
    flash(f'اتحذف حساب {user["name"]} وكل طلباته.', 'success')
    return redirect(url_for('admin_users'))


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

ERRORS = {
    400: ('الطلب مش مكتمل', 'يمكن الصفحة فضلت مفتوحة كتير. حدّث الصفحة وجرّب تاني.'),
    403: ('مش مسموح', 'الصفحة دي مش متاحة لحسابك.'),
    404: ('الصفحة مش موجودة', 'الرابط غلط أو الصفحة اتشالت.'),
}


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
def show_error(error):
    title, text = ERRORS[error.code]
    return render_template('error/error.html', code=error.code, title=title, text=text), error.code


init_db()

if __name__ == '__main__':
    app.run(debug=True)
