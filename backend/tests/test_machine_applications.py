from sqlalchemy import select
from app.database import get_db
from app.models import MachineApplication
from test_api import make_client
from test_pool import session_headers
from test_member_services import write


def test_machine_application_lifecycle_and_isolation():
    c=make_client();admin,users=session_headers(c)
    url='/v1/services/machine-applications'
    body={'phone':'13800138000','address':'上海市测试区测试路 1 号','quantity':3}
    first=write(c,url,users[0],body,key='machine-request-once')
    assert first.status_code==200,first.text
    id=first.json()['id']
    assert write(c,url,users[0],body,key='machine-request-once').json()['id']==id
    assert c.get(url,headers=users[1]).json()['total']==0
    item=c.get(url,headers=users[0]).json()['items'][0]
    assert item['phone']==body['phone'] and item['status']=='SUBMITTED' and item['completed_at'] is None
    db=next(c.app.dependency_overrides[get_db]())
    stored=db.scalar(select(MachineApplication).where(MachineApplication.id==id))
    assert body['phone'] not in stored.phone_encrypted
    assert body['address'] not in stored.address_encrypted
    management='/admin/services/machine-applications'
    assert c.get(management,headers=users[0]).status_code==403
    listing=c.get(management,headers=admin).json()
    assert listing['total']==1
    customer=listing['items'][0]['customer']
    from app.models import LoginAccount
    from sqlalchemy import func
    assert customer['id']==db.get(LoginAccount,item['account_id']).customer_id
    assert customer['account_count']==db.scalar(select(func.count(LoginAccount.id)).where(LoginAccount.customer_id==customer['id']))
    assert customer['name']
    assert write(c,management+f'/{id}',admin,{'status':'REJECTED','note':'','revision':1},'put').status_code==422
    update={'status':'PROCESSING','note':'已联系会员','revision':1}
    assert write(c,management+f'/{id}',admin,update,'put').status_code==200
    assert write(c,management+f'/{id}',admin,update,'put').status_code==409
    done={'status':'COMPLETED','note':'已完成开通','revision':2}
    assert write(c,management+f'/{id}',admin,done,'put',key='machine-complete-once').status_code==200
    assert write(c,management+f'/{id}',admin,done,'put',key='machine-complete-once').status_code==200
    item=c.get(url,headers=users[0]).json()['items'][0]
    assert item['status']=='COMPLETED' and item['completed_at']
    assert write(c,management+f'/{id}',admin,done|{'revision':3},'put').status_code==409
    assert c.get('/v1/workspace/notifications',headers=users[0]).json()['total']>=2


def test_machine_application_validation_and_rejection():
    c=make_client();admin,users=session_headers(c)
    url='/v1/services/machine-applications'
    body={'phone':'13800138000','address':'上海市测试区测试路 1 号','quantity':1}
    for patch in [{'phone':'123'},{'address':'     '},{'quantity':0},{'quantity':1.5}]:
        assert write(c,url,users[0],body|patch).status_code==422
    id=write(c,url,users[0],body).json()['id']
    assert write(c,f'/admin/services/machine-applications/{id}',admin,{'status':'REJECTED','revision':1,'note':'地址不完整，请重新申请'},'put').status_code==200
    item=c.get(url,headers=users[0]).json()['items'][0]
    assert item['status']=='REJECTED' and item['completed_at'] is None


def test_machine_application_migration():
    import importlib.util
    from pathlib import Path
    from sqlalchemy import create_engine, inspect, text
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    path=Path(__file__).resolve().parents[1]/'alembic/versions/a9c316de2745_machine_applications.py'
    spec=importlib.util.spec_from_file_location('machines_migration',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    with create_engine('sqlite://').begin() as connection:
        connection.execute(text('CREATE TABLE login_account (id INTEGER PRIMARY KEY)'))
        with Operations.context(MigrationContext.configure(connection)):
            module.upgrade()
            assert inspect(connection).has_table('machine_application')
            assert len(inspect(connection).get_indexes('machine_application'))==2
            module.downgrade()
            assert not inspect(connection).has_table('machine_application')
