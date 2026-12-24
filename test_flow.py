import os,re,json,tempfile,importlib,secrets
from unittest.mock import patch
import sys
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as folder:
    if "--postgres" in sys.argv:
        import pgserver
        server=pgserver.get_server(folder)
        os.environ["DATABASE_URL"]=server.get_uri()
    else:
        os.environ["DATABASE_PATH"]=folder+"/test.db"
        os.environ.pop("DATABASE_URL",None)
    os.environ.update(APP_ENV='test',RESEND_API_KEY='mock',EMAIL_FROM='test@example.org',BASE_URL='https://testserver')
    os.environ['RESET_TEST_EMAIL']='demo@example.org'
    import app
    def client():
        return TestClient(app.app,base_url='https://testserver')
    def post(c,path,**data):
        csrf=re.search('name="csrf" value="([^"]+)"',c.get(path).text)[1]
        return c.post(path,data=dict(csrf=csrf,**data))
    c=client()
    email='demo@example.org'
    pw=secrets.token_urlsafe(18)
    assert post(c,'/signup',email=email,password=pw,confirm=pw).url.path=='/login'
    importlib.reload(app)
    c=client()
    assert post(c,'/login',email=email,password=pw).url.path=='/dashboard'
    other=client()
    with patch('app.urlopen') as send:
        assert post(other,'/forgot',email='other@example.org').status_code==403
        send.assert_not_called()
        assert post(other,'/forgot',email=email).status_code==200
        message=json.loads(send.call_args.args[0].data)
        assert message['to']==[email]
        path=message['text'].split('https://testserver')[1]
    new=secrets.token_urlsafe(18)
    assert post(other,path,password=new,confirm=new).url.path=='/login'
    assert post(other,path,password=new,confirm=new).status_code==400
    assert c.get('/dashboard').url.path=='/login'
    assert post(c,'/login',email=email,password=new).url.path=='/dashboard'
    print('PASS')
    if "--postgres" in sys.argv: server.cleanup()
