import io
from datetime import date
from uuid import uuid4
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from test_intelligence import client, stored_contract, tenant

from app import storage
from app.schemas import RegulationInput
from app.workbench import reminder_stage
from app.workbench_files import tracked_change


def email(headers):
    return client.get('/me', headers=headers).json()['email']


def test_impact_requires_review_and_creates_one_scoped_obligation():
    first, other, viewer = tenant(), tenant(), tenant('viewer')
    source = f'tamin-{uuid4()}'
    old, new = [storage.create_regulation(RegulationInput(title='بخشنامه آزمایشی', body=body,
                 source_name=source, source_version=version, source_url='https://law.tamin.ir/',
                 effective_from=f'2027-01-0{version}'))[0] for version, body in [('1', 'بیمه متن قبلی'), ('2', 'بیمه متن اصلاح شده')]]
    stored_contract(first, body='تعهد بیمه پیمانکار الزامی است')
    stored_contract(other, body='تعهد بیمه سازمان دیگر')
    query = {'previous_id': old.id, 'current_id': new.id, 'terms': ['بیمه']}
    data = client.post('/workbench/impact/preview', headers=first, json=query).json()
    assert len(data['candidates']) == 1
    assert '+بیمه متن اصلاح شده' in data['diff']
    contract = data['candidates'][0]
    payload = {**query, 'contract_id': contract['id'], 'owner_email': email(first), 'due_on': '2027-02-01', 'verified': True}
    for headers, request, status in [(first, {**payload, 'verified': False}, 422), (viewer, payload, 403),
                                     (other, payload, 404), (first, payload, 201), (first, payload, 409)]:
        response = client.post('/workbench/impact/confirm', headers=headers, json=request)
        assert response.status_code == status, response.text
    assert len(client.get('/obligations', headers=first).json()) == 1
    assert client.get('/obligations', headers=other).json() == []


def test_renewal_evidence_and_notice_date_are_distinct():
    admin, other = tenant(), tenant()
    clause = 'اخطار باید سی روز پیش از پایان قرارداد ارسال شود.'
    stored_contract(admin, body=clause)
    payload = {'contract_key': 'c-1', 'version': '1', 'term_end': '2027-01-10', 'notice_days': 30,
               'evidence': clause, 'owner_email': email(admin), 'verified': True}
    assert client.post('/workbench/renewals', headers=admin, json={**payload, 'evidence': 'این متن در نسخه نیست'}).status_code == 422
    response = client.post('/workbench/renewals', headers=admin, json=payload)
    assert response.status_code == 201, response.text
    assert date.fromisoformat(response.json()['notice_deadline']) == date(2026, 12, 11)
    assert client.post('/workbench/renewals', headers=admin, json=payload).status_code == 409
    assert client.get('/workbench/renewals', headers=admin).json()[0]['term_end'] == '2027-01-10'
    assert client.get('/workbench/renewals', headers=other).json() == []
    task = response.json()['obligation_id']
    calendar_path = f'/workbench/renewals/{task}/calendar'
    assert client.get(calendar_path, headers=other).status_code == 404
    calendar = client.get(calendar_path, headers=admin)
    assert calendar.status_code == 200 and 'DTSTART;VALUE=DATE:20261211' in calendar.text
    assert calendar.text.count('BEGIN:VALARM') == 3
    assert email(admin) not in calendar.text
    assert client.put(f'/obligations/{task}/status', headers=admin, json={'status': 'done'}).status_code == 200
    assert client.get('/workbench/renewals', headers=admin).json() == []
    assert [reminder_stage(days) for days in [-1, 0, 7, 8, 31]] == ['overdue', 'due', 'urgent', 'upcoming', 'scheduled']


def test_persian_intake_links_fields_to_their_original_line():
    data = 'شرکت تست\nمبلغ قرارداد ۲۵۰ میلیون ریال\nتاریخ پایان ۱۴۰۶/۰۶/۳۱'.encode()
    response = client.post('/workbench/intake', headers=tenant(), files={'file': ('test.txt', data)})
    assert response.status_code == 200, response.text
    amount, end = response.json()['candidates']
    assert (amount['line'], amount['page'], amount['value']) == (2, 1, '250000000 ریال')
    assert amount['verification_required'] and '۲۵۰' in amount['evidence']
    assert end['line'] == 3


def word_fixture():
    doc = Document()
    para = doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0]
    para._p.get_or_add_pPr().append(OxmlElement('w:bidi'))
    para.add_run('سقف پرداخت ده میلیون تومان است.').bold = True
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def test_word_redline_keeps_table_rtl_and_native_revision_tags():
    admin = tenant()
    original = word_fixture()
    response = client.post('/workbench/redline', headers=admin, files={'file': ('contract.docx', original)},
                           data={'old': 'ده میلیون', 'new': 'بیست میلیون'})
    assert response.status_code == 200, response.text
    updated = Document(io.BytesIO(response.content))
    body = updated.element.body
    assert body.xpath('.//w:tbl//w:bidi')
    assert body.xpath('.//w:del/w:r/w:delText/text()') == ['ده میلیون']
    assert body.xpath('.//w:ins/w:r/w:t/text()') == ['بیست میلیون']
    assert body.xpath('.//w:ins/w:r/w:rPr/w:b')
    with ZipFile(io.BytesIO(original)) as archive:
        assert b'<w:ins ' not in archive.read('word/document.xml')
    assert Document(io.BytesIO(tracked_change(original, 'ده میلیون', ''))).element.body.xpath('.//w:del')
    assert client.post('/workbench/redline', headers=admin, files={'file': ('contract.docx', original)},
                       data={'old': 'عبارت ناموجود', 'new': 'پیشنهاد'}).status_code == 422


def test_finance_reconciliation_is_read_only_and_handles_partial_payments():
    expected = 'شناسه قرارداد,مرحله,مبلغ تومان\nالف,یک,۱۰۰\nالف,دو,۲۰۰\nالف,سه,۵۰\n'.encode()
    actual = 'contract_key,milestone,amount_toman\nالف,یک,۳۰\nالف,یک,۲۰\nالف,سه,۶۰\nب,یک,۱۵\n'.encode()
    files = {'approved': ('approved.csv', expected), 'actual': ('actual.csv', actual)}
    assert client.post('/workbench/reconciliation', files=files).status_code == 401
    admin = tenant()
    response = client.post('/workbench/reconciliation', headers=admin, files=files)
    assert response.status_code == 200, response.text
    rows = response.json()['rows']
    assert {row['status'] for row in rows} == {'underpaid', 'missing', 'overpaid', 'unplanned'}
    assert next(row for row in rows if row['status'] == 'underpaid')['variance_toman'] == -50
    assert client.get('/obligations', headers=admin).json() == []


def test_workbench_static_assets_are_available():
    assert 'href="workbench.html"' in client.get('/').text
    assert 'workbench.js' in client.get('/workbench.html').text
    assert client.get('/workbench.js').status_code == 200
    assert client.get('/workbench.css').status_code == 200
