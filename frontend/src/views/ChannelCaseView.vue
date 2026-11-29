<template>
  <section class="page" data-module="channel_case">
    <header class="page-head">
      <div>
        <h2>渠道案件转交</h2>
        <p class="page-desc">
          主管把合作渠道在新旧片区之间转交：未领取件随渠道转走，已领取/已办结件历史归属冻结；
          新件归新区经办领取，旧区不能再从旧清单领取。
        </p>
      </div>
    </header>

    <div class="identity-bar" data-testid="identity-bar">
      <label class="filter-item">
        <span>当前片区</span>
        <select v-model="region" data-testid="identity-region" @change="reloadAll">
          <option value="东区">东区</option>
          <option value="西区">西区</option>
        </select>
      </label>
      <label class="filter-item">
        <span>当前经办</span>
        <input v-model="handler" data-testid="identity-handler" @change="reloadAll" />
      </label>
      <small class="page-desc">领取与受理均按此身份做区级归属校验。</small>
    </div>

    <p v-if="message" class="page-desc" :class="messageOk ? 'ok-text' : 'error-text'" data-testid="flash-message">
      {{ message }}
    </p>

    <!-- 一、贷款申请待办 -->
    <h3 class="section-title">贷款申请待办（本区队列 + 本人已领取事项）</h3>
    <table class="data-table" data-testid="todo-table">
      <thead>
        <tr>
          <th>申请ID</th><th>申请人</th><th>渠道</th><th>区级归属</th><th>领取状态</th>
          <th>领取经办</th><th>申请状态</th><th>历史归属</th><th>待办提示</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in todoRows" :key="String(row.id)" :data-testid="`todo-row-${row.id}`">
          <td>{{ row.id }}</td>
          <td>{{ row.申请人 }}</td>
          <td>{{ row.申请渠道 }}</td>
          <td>{{ row.区级归属 }}</td>
          <td>{{ row.领取状态 }}</td>
          <td>{{ row.领取经办 || '—' }}</td>
          <td>{{ row.status }}</td>
          <td>{{ row.历史归属片区 ? `${row.历史归属片区} / ${row.历史经办}` : '—' }}</td>
          <td>{{ row.待办提示 }}</td>
          <td class="row-actions">
            <button
              v-if="row.可领取"
              class="link"
              type="button"
              :data-testid="`claim-${row.id}`"
              @click="claim(row)"
            >领取</button>
            <button
              v-if="row.可受理"
              class="link"
              type="button"
              :data-testid="`accept-${row.id}`"
              @click="accept(row)"
            >受理申请</button>
            <span v-if="!row.可领取 && !row.可受理" class="page-desc">—</span>
          </td>
        </tr>
        <tr v-if="!todoRows.length">
          <td colspan="10" class="empty-state">当前片区与经办暂无渠道案件待办</td>
        </tr>
      </tbody>
    </table>

    <!-- 二、渠道转交 -->
    <h3 class="section-title">合作渠道与案件转交</h3>
    <table class="data-table" data-testid="channel-table">
      <thead>
        <tr>
          <th>渠道编号</th><th>渠道名称</th><th>合作类型</th><th>所属片区</th>
          <th>合作状态</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="ch in channels" :key="String(ch.id)" :data-testid="`channel-row-${ch.id}`">
          <td>{{ ch.渠道编号 }}</td>
          <td>{{ ch.渠道名称 }}</td>
          <td>{{ ch.合作类型 }}</td>
          <td>{{ ch.所属片区 }}</td>
          <td>{{ ch.合作状态 }}</td>
          <td class="row-actions">
            <button
              v-if="ch.status === '合作中'"
              class="link"
              type="button"
              :data-testid="`transfer-${ch.id}`"
              @click="openTransfer(ch)"
            >案件转交</button>
            <span v-else class="page-desc">非合作中不可转交</span>
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showTransfer" class="modal-backdrop" data-testid="transfer-modal">
      <form class="modal" @submit.prevent="submitTransfer">
        <h3>渠道案件转交 · {{ transferRow?.渠道名称 }}</h3>
        <p class="page-desc">
          当前归属：{{ transferRow?.所属片区 }} → 目标：{{ transferForm.target_region }}
        </p>
        <label class="create-field">
          <span>目标片区</span>
          <select v-model="transferForm.target_region" data-testid="transfer-region">
            <option v-for="item in transferRegionOptions" :key="item" :value="item">{{ item }}</option>
          </select>
        </label>
        <label class="create-field">
          <span>转交主管</span>
          <input v-model="transferForm.operator" data-testid="transfer-operator" required />
        </label>
        <label class="create-field">
          <span>转交说明</span>
          <input v-model="transferForm.remark" data-testid="transfer-remark" placeholder="选填" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showTransfer = false">取消</button>
          <button class="btn primary" data-testid="submit-transfer" type="submit" :disabled="acting">
            {{ acting ? '提交中…' : '确认转交' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 三、渠道案件总览 -->
    <h3 class="section-title">渠道案件总览（新旧片区受理接续）</h3>
    <form class="filter-bar" @submit.prevent="reloadCases">
      <label class="filter-item">
        <span>渠道编号</span>
        <input v-model="caseFilter.渠道编号" data-testid="filter-channel" placeholder="如 Q" />
      </label>
      <label class="filter-item">
        <span>片区</span>
        <input v-model="caseFilter.region" data-testid="filter-region" placeholder="东区/西区" />
      </label>
      <label class="filter-item">
        <span>经办</span>
        <input v-model="caseFilter.handler" data-testid="filter-handler" />
      </label>
      <button class="btn" data-testid="case-query" type="submit">查询</button>
    </form>
    <table class="data-table" data-testid="case-table">
      <thead>
        <tr>
          <th>案件编号</th><th>关联申请</th><th>渠道</th><th>当前片区</th><th>领取状态</th>
          <th>领取经办</th><th>历史归属</th><th>转交记录</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="c in caseRows" :key="String(c.id)" :data-testid="`case-row-${c.id}`">
          <td>{{ c.案件编号 }}</td>
          <td>#{{ c.关联申请 }}</td>
          <td>{{ c.渠道名称 }}（{{ c.渠道编号 }}）</td>
          <td>{{ c.当前片区 }}</td>
          <td>{{ c.领取状态 }}</td>
          <td>{{ c.领取经办 || '—' }}</td>
          <td>{{ c.历史归属片区 ? `${c.历史归属片区} / ${c.历史经办}` : '—' }}</td>
          <td>{{ c.转交记录 || '—' }}</td>
        </tr>
        <tr v-if="!caseRows.length">
          <td colspan="8" class="empty-state">暂无符合条件的渠道案件</td>
        </tr>
      </tbody>
    </table>

    <!-- 四、登记渠道新申请 -->
    <h3 class="section-title">登记渠道贷款申请</h3>
    <form class="filter-bar" @submit.prevent="submitNewApp">
      <label class="filter-item">
        <span>申请人</span>
        <input v-model="newApp.申请人" data-testid="new-applicant" required />
      </label>
      <label class="filter-item">
        <span>身份证号</span>
        <input v-model="newApp.身份证号" data-testid="new-idno" required />
      </label>
      <label class="filter-item">
        <span>贷款金额(万)</span>
        <input v-model="newApp.贷款金额" data-testid="new-amount" type="number" required />
      </label>
      <label class="filter-item">
        <span>渠道编号</span>
        <input v-model="newApp.渠道编号" data-testid="new-channel" placeholder="如 Q" required />
      </label>
      <button class="btn primary" data-testid="submit-new-app" type="submit" :disabled="acting">
        登记并按渠道当前片区入待办
      </button>
    </form>

    <footer class="page-foot">
      <span>待办 {{ todoRows.length }} 条 · 案件 {{ caseRows.length }} 条 · 渠道 {{ channels.length }} 个</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  claimApplication,
  createEntry,
  listEntries,
  loadChannelCases,
  loadTodoBoard,
  runAction,
  transferChannel,
} from '@/api/backend-service'
import type { ActionResult, EntryRow, TodoRow } from '@/data/types'

const region = ref('东区')
const handler = ref('东区经办')
const acting = ref(false)
const message = ref('')
const messageOk = ref(true)

const todoRows = ref<TodoRow[]>([])
const channels = ref<EntryRow[]>([])
const caseRows = ref<EntryRow[]>([])
const caseFilter = ref({ 渠道编号: '', region: '', handler: '' })

const showTransfer = ref(false)
const transferRow = ref<EntryRow | null>(null)
const transferForm = ref({ target_region: '西区', operator: '审批主管', remark: '' })
const transferRegionOptions = ref<string[]>(['西区'])

const blankApp = () => ({
  申请人: '',
  身份证号: '',
  贷款金额: '',
  渠道编号: '',
})
const newApp = ref(blankApp())

function flash(result: ActionResult) {
  message.value = result.message
  messageOk.value = result.ok
}

async function loadBoard() {
  const data = await loadTodoBoard(handler.value, region.value)
  todoRows.value = data.items
}

async function loadChannels() {
  const data = await listEntries('channel_mgmt', {})
  channels.value = data.items
}

async function reloadCases() {
  const filters: Record<string, string> = {}
  if (caseFilter.value.渠道编号) filters.channel_code = caseFilter.value.渠道编号
  if (caseFilter.value.region) filters.region = caseFilter.value.region
  if (caseFilter.value.handler) filters.handler = caseFilter.value.handler
  const data = await loadChannelCases(filters)
  caseRows.value = data.items
}

async function reloadAll() {
  message.value = ''
  try {
    await Promise.all([loadBoard(), loadChannels(), reloadCases()])
  } catch (error) {
    message.value = error instanceof Error ? error.message : '数据加载失败'
    messageOk.value = false
  }
}

async function claim(row: TodoRow) {
  acting.value = true
  try {
    flash(await claimApplication(Number(row.id), handler.value, region.value))
    await reloadAll()
  } finally {
    acting.value = false
  }
}

async function accept(row: TodoRow) {
  acting.value = true
  try {
    const result = await runAction(
      'application',
      Number(row.id),
      '受理申请',
      { handler: handler.value, region: region.value },
    )
    flash(result)
    await reloadAll()
  } finally {
    acting.value = false
  }
}

function openTransfer(channel: EntryRow) {
  transferRow.value = channel
  const current = String(channel.所属片区 ?? '')
  transferRegionOptions.value = current === '西区' ? ['东区'] : ['西区']
  transferForm.value = {
    target_region: transferRegionOptions.value[0],
    operator: '审批主管',
    remark: '',
  }
  showTransfer.value = true
}

async function submitTransfer() {
  if (!transferRow.value) return
  acting.value = true
  try {
    const result = await transferChannel(
      Number(transferRow.value.id),
      transferForm.value.target_region,
      transferForm.value.operator,
      transferForm.value.remark,
    )
    flash(result)
    showTransfer.value = false
    await reloadAll()
  } finally {
    acting.value = false
  }
}

async function submitNewApp() {
  acting.value = true
  try {
    const result = await createEntry('application', { ...newApp.value })
    flash(result)
    if (result.ok) newApp.value = blankApp()
    await reloadAll()
  } finally {
    acting.value = false
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.identity-bar {
  display: flex;
  gap: 14px;
  align-items: flex-end;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 10px 14px;
  margin-bottom: 14px;
}
.section-title {
  font-size: 15px;
  margin: 20px 0 8px;
}
.ok-text {
  color: #067647;
}
</style>
