import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from v2.engine import Engine
from v2.platform import Simulator
from v2.web import create,account

ORIGIN="http://127.0.0.1:8765"
PASSWORD="fictional-test-only"


class HouseholdTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.e=Engine(Path(tmp.name).resolve()/"web",Simulator())
        with self.e.session() as s:
            s["users"]={"admin":account(PASSWORD,True),"sam":account(PASSWORD,False)}
            self.e.save(s)
        self.app=create(self.e,"practice")
        self.client=self.app.test_client()
        self.headers={"Origin":ORIGIN}

    def post(self,op,**kw):
        return self.client.post("/api",base_url=ORIGIN,json=dict(op=op,**kw),headers=self.headers)

    def login(self,name):
        state,csrf=self.post("login",name=name,password=PASSWORD).get_json()
        self.headers["X-CSRF"]=csrf
        return state["revision"]

    def test_roles_and_session(self):
        self.assertEqual(self.post("state").status_code,401)
        self.assertEqual(self.post("login",name="sam",password="invalid").status_code,401)
        rev=self.login("sam")
        for op in ("plan","user","approve","pause","setup","discover","select","review","reconcile"):
            self.assertEqual(self.post(op,revision=rev).status_code,403)
        self.assertNotIn("history",self.post("state").get_json()[0])
        self.assertEqual(self.post("logout").status_code,200)
        self.assertEqual(self.post("state").status_code,401)

    def test_expiry(self):
        with patch("v2.web.time.monotonic",return_value=0):
            self.login("admin")
        with patch("v2.web.time.monotonic",return_value=3601):
            self.assertEqual(self.post("state").status_code,401)

    def test_csrf_origin(self):
        rev=self.login("admin")
        for h in ({"Origin":ORIGIN},{"Origin":"https://bad"},dict(self.headers,Forwarded="for=bad")):
            self.headers=h
            self.assertEqual(self.post("pause",revision=rev).status_code,403)

    def test_two_clients(self):
        first=self.client
        rev=self.login("sam")
        headers=self.headers.copy()
        self.client=self.app.test_client()
        self.login("admin")
        self.assertEqual(self.post("pause",revision=rev).status_code,200)
        self.client,self.headers=first,headers
        self.assertEqual(self.post("activate",revision=rev,identity="off",confirm=True).status_code,409)

    def test_household_workflow(self):
        rev=self.login("admin")
        response=self.post("setup",revision=rev,zone="America/Chicago",zones=[
            dict(Zone=1,Name="Eaves",Start=1,End=9,Count=9)])
        self.assertEqual(response.status_code,200)
        rev=self.login("sam")
        draft=dict(whole=True,mode=0,speed=80,brightness=255,areas=[
            dict(groups=[],steps=[dict(color="#ff0000",count=3),dict(color="#ffffff",count=3)])])
        self.assertEqual(len(self.post("preview",revision=rev,draft=draft).get_json()["frame"]),9)
        state=self.post("create",revision=rev,name="Candy",draft=draft).get_json()[0]
        identity=state["record"]["identities"]["Candy"]
        draft["mode"]=1
        state=self.post("edit",name="Candy",source="Candy",revision=state["revision"],draft=draft).get_json()[0]
        self.assertEqual(state["record"]["identities"]["Candy"],identity)
        state=self.post("activate",identity=identity,confirm=True,revision=state["revision"]).get_json()[0]
        self.assertEqual(state["playback"]["effect"]["mode"],1)
        rev=self.login("admin")
        self.post("user",name="bob",password=PASSWORD,admin=False,revision=rev)
        rev=self.login("bob")
        self.assertEqual(self.post("delete",revision=rev,source="Candy",name="Candy",confirm="Candy").status_code,403)
        self.assertEqual(self.post("edit",revision=rev,source="Candy",name="Candy",draft=draft).status_code,403)
