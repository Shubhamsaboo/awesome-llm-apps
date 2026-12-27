import { test } from "node:test";
import assert from "node:assert/strict";
import {registerHooks} from "node:module";

const calls = [];
let user;
const tripPlan = {
  async findMany(q) { calls.push(q.where); return []; },
  async findUnique(q) { calls.push(q.where); return null; },
  async create(q) { calls.push(q.data.userId); return {id:"trip"}; },
};
const tripPlanStatus = {async findUnique(){return null;}, async upsert(q){calls.push(q.update.status);}};
const plan_tasks = {async aggregate(){return {_max:{id:null}};}, async findFirst(){return null;}};
globalThis.fakeDb = {tripPlan, tripPlanStatus, plan_tasks,
  async $transaction(run){return run({tripPlanStatus, plan_tasks, async $queryRaw(){return [];}});}};
globalThis.session = () => user && {user:{id:user}};
const sources = new Map([
  ["@/lib/prisma","export const prisma=globalThis.fakeDb"],
  ["@/lib/auth","export const auth={api:{getSession:globalThis.session}}"],
  ["next/server","export const NextRequest=Request,NextResponse=Response"],
]);
const hooks = registerHooks({resolve(id,ctx,next){
  if (id === "@/lib/plan-attempts") return {url:new URL("../lib/plan-attempts.ts",import.meta.url).href,shortCircuit:true};
  if (sources.has(id)) return {url:"data:text/javascript,"+encodeURIComponent(sources.get(id)),shortCircuit:true};
  return next(id,ctx);
}});
const list = await import("../app/api/plans/route.ts");
const item = await import("../app/api/plans/[id]/route.ts");
const retry = await import("../app/api/plans/[id]/retry/route.ts");
const submit = await import("../app/api/plan/submit/route.ts");
hooks.deregister();
const ctx = {params:Promise.resolve({id:"trip"})};
const req = {headers:new Headers(),json:async()=>({name:"x",destination:"y",startingLocation:"z",travelDates:{start:"today"},userId:"other"})};
test("all five routes reject anonymous requests before database access",async()=>{
  for(const fn of [list.GET,item.GET,item.DELETE,retry.POST,submit.POST]) {
    assert.equal((await fn(req,ctx)).status,401);
  }
  assert.deepEqual(calls,[]);
});
test("reads, retries and deletes require ownership",async()=>{
  user="alice";
  process.env.BACKEND_API_SECRET="fixture";
  process.env.BACKEND_API_URL="https://planner.invalid";
  assert.equal((await list.GET(req)).status,200);
  assert.deepEqual(calls.pop(),{userId:user});
  for(const fn of [item.GET,item.DELETE,retry.POST]){
    assert.equal((await fn(req,ctx)).status,404);
    assert.deepEqual(calls.pop(),{id:"trip",userId:user});
  }
});
test("submit uses authenticated identity and records backend failure",async t=>{
  user="alice";
  process.env.BACKEND_API_URL="https://planner.invalid";
  process.env.BACKEND_API_SECRET="";
  assert.equal((await submit.POST(req)).status,503);
  process.env.BACKEND_API_SECRET="fixture";
  const send=t.mock.method(globalThis,"fetch",async()=>new Response("",{status:503}));
  assert.equal((await submit.POST(req)).status,500);
  assert.equal(send.mock.calls[0].arguments[1].headers["X-Plan-Key"],"fixture");
  assert.deepEqual(calls,["alice","failed"]);
});
