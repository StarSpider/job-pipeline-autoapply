"""Local stand-ins for real portals (tests only)."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SUBMISSIONS: list[dict] = []


def _page(title: str, body: str) -> str:
    return (f'<!doctype html><html><head><meta charset="utf-8"><title>{title}</title>'
            '<style>body{font-family:sans-serif;max-width:720px;margin:30px auto}.f{margin:12px 0}'
            'label{display:block;font-weight:600}.opts{display:none;border:1px solid #999}.open .opts{display:block}'
            '.err{color:#b00}</style></head><body>'
            f"<h1>{title}</h1>{body}</body></html>")


GREENHOUSE = _page("Acme Labs - Backend Engineer", """
<form method="post" action="/greenhouse/submit" enctype="multipart/form-data">
 <div class="f"><label for="fn">First Name *</label><input id="fn" name="first_name" required></div>
 <div class="f"><label for="ln">Last Name *</label><input id="ln" name="last_name" required></div>
 <div class="f"><label for="em">Email *</label><input id="em" name="email" type="email" required></div>
 <div class="f"><label for="ph">Phone</label><input id="ph" name="phone"></div>
 <div class="f"><label for="cv">Resume/CV *</label><input id="cv" name="resume" type="file" required></div>
 <div class="f"><label for="li">LinkedIn Profile</label><input id="li" name="linkedin"></div>
 <div class="f"><label for="auth">Are you legally authorized to work in India? *</label>
   <select id="auth" name="auth" required><option value="">Select...</option><option>Yes</option><option>No</option></select></div>
 <div class="f"><label for="ctc">Expected CTC (in LPA) *</label><input id="ctc" name="ctc" required></div>
 <div class="f"><label for="why">Why do you want to work at this company? *</label><textarea id="why" name="why" required></textarea></div>
 <fieldset class="f"><legend>Which of these have you used in production? *</legend>
   <label><input type="checkbox" name="tech" value="kafka"> Kafka</label>
   <label><input type="checkbox" name="tech" value="k8s"> Kubernetes</label>
   <label><input type="checkbox" name="tech" value="eks"> AWS EKS</label>
   <label><input type="checkbox" name="tech" value="rust"> Rust</label></fieldset>
 <div class="f"><label for="g">Gender</label><select id="g" name="gender"><option value="">Select...</option>
   <option>Male</option><option>Female</option><option>Decline to self identify</option></select></div>
 <div class="f"><label><input type="checkbox" id="consent" name="consent" required> I consent to Acme Labs storing my data for recruiting *</label></div>
 <button type="submit">Submit Application</button>
</form>""")

LEVER = _page("Bolt Pay - Platform Engineer", """
<form method="post" action="/lever/submit" enctype="multipart/form-data">
 <div class="f"><label for="nm">Legal full name ✱</label><input id="nm" name="name" required></div>
 <div class="f"><label for="em">Email ✱</label><input id="em" name="email" required></div>
 <div class="f"><label for="cv">Resume/CV ✱</label><input id="cv" name="resume" type="file" required></div>
 <div class="f"><label for="org">Current employer</label><input id="org" name="org"></div>
 <div class="f"><div class="application-label">Are you willing to relocate? *</div>
   <label><input type="radio" name="reloc" value="yes" required> Yes</label>
   <label><input type="radio" name="reloc" value="no"> No</label></div>
 <div class="f" id="npw"><label id="npl">Notice period *</label>
   <div id="np" role="combobox" aria-labelledby="npl" tabindex="0" style="border:1px solid #888;padding:6px">
     <input id="npi" style="border:0" autocomplete="off"><span class="value"></span></div>
   <div class="opts" role="listbox"><div role="option">Immediate</div><div role="option">15 days</div>
     <div role="option">30 days</div><div role="option">60 days</div><div role="option">90 days</div></div>
   <input type="hidden" name="notice" id="npv"></div>
 <button type="submit">Submit application</button>
</form>
<script>
 const w=document.getElementById('npw'), box=document.getElementById('np'), inp=document.getElementById('npi');
 box.addEventListener('click',()=>w.classList.add('open'));
 inp.addEventListener('input',()=>{w.classList.add('open');for(const o of w.querySelectorAll('[role=option]'))o.style.display=o.textContent.toLowerCase().includes(inp.value.toLowerCase())?'':'none'});
 document.addEventListener('keydown',e=>{if(e.key==='Escape')w.classList.remove('open')});
 for(const o of w.querySelectorAll('[role=option]'))o.addEventListener('click',e=>{e.stopPropagation();inp.value='';
   box.querySelector('.value').textContent=o.textContent;document.getElementById('npv').value=o.textContent;w.classList.remove('open');
   for(const x of w.querySelectorAll('[role=option]'))x.style.display=''});
</script>""")

WORKDAY = _page("Zen Systems - Senior Software Engineer", """
<form method="post" action="/workday/submit" enctype="multipart/form-data">
 <section id="s1"><h2>My Information</h2>
  <div class="f"><label for="a1">First Name *</label><input id="a1" name="first" required></div>
  <div class="f"><label for="a2">Last Name *</label><input id="a2" name="last" required></div>
  <div class="f"><label for="a3">Email *</label><input id="a3" name="email" required></div>
  <div class="f"><label for="a4">Phone</label><input id="a4" name="phone"></div>
  <button type="button" data-automation-id="pageFooterNextButton" onclick="go(1)">Save and Continue</button></section>
 <section id="s2" style="display:none"><h2>Application Questions</h2>
  <div class="f"><label for="b1">Notice period *</label><select id="b1" name="notice" required><option value="">Select One</option>
    <option>Immediate</option><option>30 days</option><option>60 days</option><option>90 days</option></select></div>
  <fieldset class="f"><legend>Are you willing to relocate? *</legend>
    <label><input type="radio" name="reloc" value="Yes" required> Yes</label><label><input type="radio" name="reloc" value="No"> No</label></fieldset>
  <div class="f"><label for="b3">Why do you want to work at this company? *</label><textarea id="b3" name="why" required></textarea></div>
  <button type="button" data-automation-id="pageFooterNextButton" onclick="go(2)">Save and Continue</button></section>
 <section id="s3" style="display:none"><h2>Voluntary Disclosures</h2>
  <div class="f"><label for="c1">Gender</label><select id="c1" name="gender"><option value="">Select One</option>
    <option>Male</option><option>Female</option><option>Decline to self identify</option></select></div>
  <div class="f"><label><input type="checkbox" id="c2" name="terms" required> I have read and agree to the Terms and Conditions *</label></div>
  <button type="submit" data-automation-id="pageFooterSubmitButton">Submit</button></section>
</form>
<p class="err" id="err" role="alert" style="display:none"></p>
<script>
function go(n){
  const sec=document.getElementById('s'+n);
  const missing=[...sec.querySelectorAll('[required]')].filter(e=>e.type==='radio'
     ? !sec.querySelector('input[name="'+e.name+'"]:checked') : !e.value);
  if(missing.length){missing.forEach(e=>e.setAttribute('aria-invalid','true'));
    const er=document.getElementById('err');er.textContent='Errors found: complete required fields';er.style.display='';return;}
  sec.style.display='none';document.getElementById('s'+(n+1)).style.display='';
}
</script>""")

CAPTCHA = _page("Zeta AI - ML Engineer", """<form method="post" action="/x">
 <div class="f"><label for="a">First Name</label><input id="a"></div><div class="f"><label for="b">Email</label><input id="b"></div>
 <div class="f"><label for="c">Phone</label><input id="c"></div>
 <iframe src="https://newassets.hcaptcha.com/captcha/v1/abc/static/hcaptcha.html#frame=checkbox" width="300" height="80"></iframe>
 <button type="submit">Submit</button></form>""")

PHONE_OTP = _page("Orbit - SRE", "<p>We sent a one-time code to your mobile number ending 4301 by SMS. Enter OTP to continue.</p>"
                                 '<input autocomplete="one-time-code">')
EMAIL_OTP = _page("Nimbus - SDE", "<p>We emailed a verification code to your inbox. Enter the verification code to continue.</p>"
                                  '<input autocomplete="one-time-code">')
LOGIN = _page("MegaCorp Careers", '<form><label>Email</label><input><label>Password</label><input type="password">'
                                  "<button>Sign In</button></form><p>Sign in to apply</p>")
THANKS = _page("Thanks", "<p>Thank you for applying! Your application has been received.</p>")

ROUTES = {"/greenhouse": GREENHOUSE, "/lever": LEVER, "/workday": WORKDAY, "/captcha": CAPTCHA,
          "/phone-otp": PHONE_OTP, "/email-otp": EMAIL_OTP, "/login": LOGIN}


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, html: str, code: int = 200):
        b = html.encode()
        self.send_response(code)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        for prefix, html in ROUTES.items():
            if self.path.startswith(prefix):
                return self._send(html)
        self._send("not found", 404)

    def do_POST(self):
        n = int(self.headers.get("content-length", 0))
        SUBMISSIONS.append({"path": self.path, "body": self.rfile.read(n).decode("utf-8", "replace")})
        self._send(THANKS)


def start(port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    srv = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


WORKDAY_EXP = _page("Nova Bank - Backend Engineer", """
<div id="start"><button type="button" data-automation-id="autofillWithResume" onclick="document.getElementById('start').style.display='none';document.getElementById('up').style.display=''">Autofill with Resume</button>
<button type="button">Apply Manually</button></div>
<form method="post" action="/wdexp/submit" enctype="multipart/form-data">
<section id="up" style="display:none"><h2>Upload your resume</h2><input type="file" name="resume">
 <button type="button" data-automation-id="pageFooterNextButton" onclick="document.getElementById('up').style.display='none';document.getElementById('exp').style.display=''">Continue</button></section>
<section id="exp" style="display:none"><h2>My Experience</h2>
 <div><h3>Work Experience 1</h3>
  <div class="f"><label for="t1">Job Title *</label><input id="t1" name="title1" value="Software Engineer" required></div>
  <div class="f"><label for="c1">Company *</label><input id="c1" name="company1" value="Acme Bank Grp" required></div>
  <div class="f"><label for="l1">Location</label><input id="l1" name="loc1" value=""></div>
  <div class="f"><label><input type="checkbox" id="cw1" name="current1"> I currently work here</label></div>
  <div class="f"><label for="f1">From *</label><input id="f1" name="from1" value="2023" required></div>
  <div class="f"><label for="d1">Role Description</label><textarea id="d1" name="desc1">fraud stuff</textarea></div></div>
 <div><h3>Work Experience 2</h3>
  <div class="f"><label for="t2">Job Title *</label><input id="t2" name="title2" value="Analyst" required></div>
  <div class="f"><label for="c2">Company *</label><input id="c2" name="company2" value="Globex Analytics" required></div>
  <div class="f"><label for="f2">From *</label><input id="f2" name="from2" value="" required></div>
  <div class="f"><label for="to2">To *</label><input id="to2" name="to2" value="" required></div></div>
 <div><h3>Education 1</h3>
  <div class="f"><label for="s1">School or University *</label><input id="s1" name="school1" value="Example Inst" required></div>
  <div class="f"><label for="g1">Degree *</label><select id="g1" name="degree1" required><option value="">Select One</option>
    <option>Bachelor's Degree</option><option>M.Tech</option><option>MBA</option></select></div>
  <div class="f"><label for="fs1">Field of Study</label><input id="fs1" name="field1" value=""></div></div>
 <button type="submit" data-automation-id="pageFooterSubmitButton">Submit</button></section>
</form>""")
ROUTES["/wdexp"] = WORKDAY_EXP
