"""HuntingCube typed rupees into a lakhs box (1500000 -> "150"); pdflatex's wrapped log gave "0 pages"."""
from autoapply.forms.plan import fit_amount
from autoapply.resume.tailor import pdf_pages


def test_rupees_become_lakhs_when_box_is_short():
    assert fit_amount("1500000", 3) == "15"
    assert fit_amount("1,250,000", 4) == "12.5"
    assert fit_amount("Rs. 1800000", 3) == "18"


def test_everything_else_is_untouched():
    assert fit_amount("1500000", None) == "1500000"      # no limit on the box
    assert fit_amount("15", 3) == "15"                    # already fits
    assert fit_amount("90 days notice", 5) == "90 days notice"
    assert fit_amount("123456789", 3) == "123456789"      # 1234.57 lakhs still does not fit
    assert fit_amount("50000", 3) == "50000"              # under 1 lakh: not a rupee CTC


def test_page_count_survives_pdflatex_line_wrapping(tmp_path):
    log = ("Output written on Oracle_SeniorApplicationSoftwareEngineer_2026-12-19.pdf (\n"
           "2 pages, 52044 bytes).\n")
    assert pdf_pages(tmp_path / "x.pdf", log) == 2


def test_page_count_falls_back_to_the_pdf(tmp_path):
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.5\n<< /Type /Pages /Kids [1 0 R 2 0 R] /Count 2 >>\n<< /Type /Page >>\n<< /Type /Page >>")
    assert pdf_pages(pdf, "nothing useful") == 2
    pdf.write_bytes(b"<< /Type /Page >><< /Type /Page >><< /Type /Page >>")
    assert pdf_pages(pdf, "") == 3
    assert pdf_pages(tmp_path / "missing.pdf", "") == 0


def test_read_back_accepts_reformatted_phone_numbers():
    from autoapply.forms.page import Field, PlanItem, read_back_ok
    item = PlanItem(Field(uid="f1", label="Phone*", type="text", options=[], required=True), value="9000000000")
    assert read_back_ok(item, "90000 00000")
    assert read_back_ok(item, "+91 9000000000") is False   # a different number must still fail
    assert not read_back_ok(item, "")


def test_read_back_accepts_calling_code_display():
    from autoapply.forms.page import Field, PlanItem, read_back_ok
    item = PlanItem(Field(uid="f2", label="Country*", type="dropdown", options=["India+91"], required=True), picks=["India+91"])
    assert read_back_ok(item, "+91")
    assert not read_back_ok(item, "+44")
    assert not read_back_ok(item, "")


def test_oracle_hcm_links_are_recognised_but_lookalikes_are_not():
    from autoapply.sites import site_of
    assert site_of("https://eeho.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/job/354514/") == "oraclehcm"
    assert site_of("https://fa-etvl-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/1") == "oraclehcm"
    assert site_of("https://evil.example/eeho.fa.us2.oraclecloud.com/x") == "company site"
    assert site_of("https://eeho.fa.us2.oraclecloud.com.evil.example/x") == "company site"
