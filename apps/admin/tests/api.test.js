import { test, beforeEach } from 'node:test'
import assert from 'node:assert/strict'
import { request } from '../src/api.js'
let memory, redirects
beforeEach(() => {
  memory = new Map([['admin_token','expired'],['admin_refresh_token','refresh']]); redirects=[]
  globalThis.localStorage = {getItem:key=>memory.get(key)||null,setItem:(key,value)=>memory.set(key,value),removeItem:key=>memory.delete(key)}
  globalThis.window = {location:{pathname:'/pool',assign:path=>redirects.push(path)}}
})
const result=(status, body)=>({status,ok:status>=200&&status<300,json:async()=>body})
test('parallel expired requests share one admin-scoped refresh', async()=>{
  let renewals=0
  globalThis.fetch=async(url,opts)=>{
    if(url.endsWith('/admin/auth/refresh')){renewals++;await new Promise(resolve=>setTimeout(resolve,10));return result(200,{access_token:'fresh',refresh_token:'new-refresh'})}
    return opts.headers.Authorization==='Bearer fresh'?result(200,{ok:true}):result(401,{})
  }
  assert.deepEqual(await Promise.all([request('/admin/pool'),request('/admin/me')]),[{ok:true},{ok:true}])
  assert.equal(renewals,1);assert.equal(redirects.length,0)
})
test('refresh server failure preserves credentials for retry',async()=>{
  globalThis.fetch=async url=>url.endsWith('/admin/auth/refresh')?result(503,{}):result(401,{})
  await assert.rejects(request('/admin/pool'),/服务暂不可用/)
  assert.equal(memory.get('admin_refresh_token'),'refresh');assert.equal(redirects.length,0)
})
test('rejected refresh signs out instead of looping',async()=>{
  globalThis.fetch=async()=>result(401,{})
  await assert.rejects(request('/admin/pool'),/登录已失效/)
  assert.equal(memory.has('admin_token'),false);assert.deepEqual(redirects,['/login'])
})
test('validation errors expose readable messages and status',async()=>{
  globalThis.fetch=async()=>result(422,{detail:[{msg:'下限不能大于上限'}]})
  await assert.rejects(request('/admin/task-config'),error=>error.status===422&&error.message==='下限不能大于上限')
})

test('old request cannot replay an action after switching admin accounts', async()=>{
  memory.set('admin_session_id','first-login')
  let calls = 0
  globalThis.fetch = async()=>{
    calls++
    memory.set('admin_session_id','second-login')
    memory.set('admin_token','second-token')
    memory.set('admin_refresh_token','second-refresh')
    return result(401,{})
  }
  await assert.rejects(request('/admin/adjustments',{method:'POST',body:'{}'}),/登录已切换/)
  assert.equal(calls,1)
  assert.equal(memory.get('admin_token'),'second-token')
  assert.equal(redirects.length,0)
})

test('failed old refresh cannot sign out a newly logged in administrator', async()=>{
  memory.set('admin_session_id','first-login')
  globalThis.fetch = async url=>{
    if(url.endsWith('/admin/auth/refresh')){
      memory.set('admin_session_id','second-login')
      memory.set('admin_token','second-token')
      memory.set('admin_refresh_token','second-refresh')
    }
    return result(401,{})
  }
  await assert.rejects(request('/admin/pool'),/登录已切换/)
  assert.equal(memory.get('admin_token'),'second-token')
  assert.equal(redirects.length,0)
})
