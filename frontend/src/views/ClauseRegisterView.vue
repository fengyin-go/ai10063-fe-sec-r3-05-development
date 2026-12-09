<template>
  <section class="page" data-module="clause_register">
    <header class="page-head">
      <div>
        <h2>条款登记</h2>
        <p class="page-desc">
          粘贴条款时只保留段落与普通强调；未知元素被剥离，正文不会发起外部请求。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记条款
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">条款总数</span>
        <strong class="stat-value">{{ total }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">我持有撤销的粘贴</span>
        <strong class="stat-value">{{ myUndoCount }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">我可迁移的签署</span>
        <strong class="stat-value">{{ myClaimCount }}</strong>
      </article>
    </div>

    <div class="filter-bar">
      <label class="filter-item">
        <span>操作人</span>
        <input v-model="actor" data-testid="actor" placeholder="输入当前操作人（甲 / 乙）" />
      </label>
      <button class="btn" data-testid="refresh" type="button" @click="reload">刷新</button>
    </div>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>登记编号</th><th>条款标题</th><th>登记人</th><th>段落数</th>
          <th>条款状态</th><th>生效版本</th><th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="row in registers"
          :key="row.id"
          :data-testid="`register-${row.id}`"
          :data-status="row['条款状态']"
        >
          <td>{{ row['登记编号'] }}</td>
          <td>
            <button class="link" type="button" :data-testid="`open-${row.id}`" @click="openRegister(row.id)">
              {{ row['条款标题'] }}
            </button>
          </td>
          <td>{{ row['登记人'] }}</td>
          <td>{{ row['段落数'] }}</td>
          <td>{{ row['条款状态'] }}</td>
          <td>{{ row['生效版本'] }}</td>
          <td class="row-actions">
            <button class="link" type="button" :data-testid="`open-${row.id}-actions`" @click="openRegister(row.id)">
              查看原文与撤销
            </button>
          </td>
        </tr>
        <tr v-if="!registers.length">
          <td colspan="7" class="empty-state">暂无条款登记，可先粘贴条款</td>
        </tr>
      </tbody>
    </table></div>

    <footer class="page-foot">
      <span>共 {{ total }} 条条款登记记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>

    <!-- 登记抽屉：受限粘贴预览 -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记条款（受限粘贴）</h3>
        <label class="create-field">
          <span>条款标题</span>
          <input v-model="draftTitle" data-testid="create-title" required />
        </label>
        <label class="create-field">
          <span>登记人</span>
          <input v-model="draftOwner" data-testid="create-owner" placeholder="例如：甲" />
        </label>
        <div class="paste-box">
          <div class="paste-head">
            <strong>剪贴板样例</strong>
            <button class="btn ghost" type="button" data-testid="load-sample" @click="loadSample">
              载入两段强调样例
            </button>
          </div>
          <label class="create-field">
            <span>text/html 风味（可直接在此粘贴；同时读取 text/plain）</span>
            <textarea
              v-model="clipboardHtml"
              data-testid="clipboard-html"
              rows="4"
              @input="schedulePreview"
              @paste.prevent="onClipboardPaste($event, 'create')"
            />
          </label>
          <label class="create-field">
            <span>text/plain 风味（模拟剪贴板）</span>
            <textarea
              v-model="clipboardPlain"
              data-testid="clipboard-plain"
              rows="3"
              @input="schedulePreview"
            />
          </label>
          <p class="paste-hint">
            允许元素：
            <code v-for="tag in allowedTags" :key="tag">{{ tag }}</code>
            <span v-if="preview?.dropped_elements.length" data-testid="dropped-elements">
              已剥离未知元素：{{ preview.dropped_elements.join('、') }}
            </span>
          </p>
        </div>

        <div v-if="preview" class="preview-pane" data-testid="paste-preview">
          <h4>受限粘贴预览</h4>
          <p
            v-for="paragraph in preview.paragraphs"
            :key="paragraph.pid"
            class="preview-paragraph"
            :data-testid="`preview-${paragraph.pid}`"
            v-html="paragraph.html"
          />
          <p class="paste-hint" data-testid="preview-plain">纯文本找回：{{ preview.plain }}</p>
          <p class="paste-hint">
            段落 {{ preview.paragraphs.length }} · 外部请求
            {{ preview.external_requests.length }}
          </p>
        </div>

        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 详情：段落原文、撤销与签署 -->
    <div v-if="active" class="modal-backdrop" data-testid="detail-modal">
      <section class="modal detail-modal">
        <header class="detail-head">
          <div>
            <h3>{{ active.title }} · {{ active.code }}</h3>
            <p class="paste-hint">
              登记人 {{ active.owner }} · 版本 V{{ active.version }} · 修订
              {{ active.revision }} · 操作人 {{ actor }}
            </p>
          </div>
          <button class="btn" type="button" data-testid="close-detail" @click="active = null">关闭</button>
        </header>

        <p v-if="conflictMessage" class="error-text" data-testid="conflict"> {{ conflictMessage }} </p>

        <h4>最终段落</h4>
        <div class="paragraph-list" data-testid="paragraph-list">
          <article
            v-for="paragraph in active.paragraphs"
            :key="paragraph.pid"
            class="paragraph-card"
            :data-testid="`paragraph-${paragraph.pid}`"
            :data-pid="paragraph.pid"
            :data-source="paragraph.source"
          >
            <div class="paragraph-body" :data-testid="`paragraph-body-${paragraph.pid}`" v-html="paragraph.html" />
            <p class="paste-hint">
              来源：{{ paragraph.source }} · 最后编辑 {{ paragraph.last_editor }}
              <span v-if="paragraph.claim" :data-testid="`claim-${paragraph.pid}`">
                · 签署保全：{{ paragraph.claim.actor }}
              </span>
            </p>
            <div class="row-actions">
              <button
                class="link"
                type="button"
                :data-testid="`edit-${paragraph.pid}`"
                @click="startEdit(paragraph)"
              >编辑</button>
              <button
                class="link"
                type="button"
                :data-testid="`replace-${paragraph.pid}`"
                @click="startPasteReplace(paragraph)"
              >粘贴替换</button>
              <button
                class="link"
                type="button"
                :data-testid="`preserve-${paragraph.pid}`"
                :disabled="Boolean(paragraph.claim)"
                @click="preserve(paragraph.pid)"
              >签署保全</button>
              <button
                v-if="paragraph.claim && paragraph.claim.actor === actor && !paragraph.claim.standalone"
                class="link"
                type="button"
                :data-testid="`migrate-${paragraph.pid}`"
                @click="migrate(paragraph.pid)"
              >迁入我的原件</button>
            </div>
            <div v-if="editingPid === paragraph.pid" class="edit-pane">
              <label class="create-field">
                <span>{{ editMode === 'paste' ? 'text/html 风味（受限粘贴）' : '段落内容（可含 p / strong / em）' }}</span>
                <textarea
                  v-model="editHtml"
                  :data-testid="`edit-html-${paragraph.pid}`"
                  rows="3"
                  @paste.prevent="onClipboardPaste($event, 'edit')"
                />
              </label>
              <label v-if="editMode === 'paste'" class="create-field">
                <span>text/plain 风味</span>
                <textarea
                  v-model="editPlain"
                  :data-testid="`edit-plain-${paragraph.pid}`"
                  rows="2"
                />
              </label>
              <div class="row-actions">
                <button class="btn primary" type="button" :data-testid="`save-${paragraph.pid}`" @click="saveEdit(paragraph)">
                  保存修改
                </button>
                <button class="btn" type="button" @click="editingPid = null">取消</button>
              </div>
            </div>
          </article>
        </div>

        <h4>我的待办</h4>
        <ul class="todo-list" data-testid="todos">
          <li v-for="todo in myTodos" :key="todo.key">{{ todo.text }}</li>
          <li v-if="!myTodos.length">当前没有与你相关的待办</li>
        </ul>

        <h4>撤销凭证</h4>
        <article
          v-for="receipt in active.receipts"
          :key="receipt.id"
          class="receipt-card"
          :data-testid="`receipt-${receipt.id}`"
          :data-state="receipt.state"
        >
          <p>
            <strong>{{ receipt.kind }}</strong> · {{ receipt.actor }} · {{ receipt.state_label }}
          </p>
          <p class="paste-hint">
            待撤销段落 {{ receipt.pending_pids.join('、') || '无' }} ·
            已被他人改 {{ receipt.modified_pids.join('、') || '无' }} ·
            已保全 {{ receipt.held_pids.join('、') || '无' }} ·
            已迁出 {{ receipt.migrated_pids.join('、') || '无' }}
          </p>
          <div class="row-actions">
            <button
              v-if="receipt.state === 'pending' && receipt.actor === actor"
              class="btn"
              type="button"
              :data-testid="`undo-${receipt.id}`"
              @click="undo(receipt.id)"
            >撤销本次粘贴</button>
            <button
              v-if="receipt.state === 'pending' && receipt.actor === actor"
              class="btn"
              type="button"
              :data-testid="`suspend-${receipt.id}`"
              @click="suspend(receipt.id)"
            >挂起整段撤销，交对方迁入</button>
            <button
              v-if="(receipt.state === 'pending' || receipt.state === 'suspended') && receipt.actor === actor"
              class="btn"
              type="button"
              :data-testid="`release-${receipt.id}`"
              @click="release(receipt.id)"
            >释放整段撤销</button>
          </div>
        </article>
        <div v-for="receipt in active.receipts" :key="`originals-${receipt.id}`" class="export-pane">
          <h4>本次粘贴可找回的原文（{{ receipt.id }}）</h4>
          <p v-for="(paragraph, index) in Object.values(receipt.originals)" :key="index">
            {{ paragraph.text }}
          </p>
        </div>

        <h4>请求记录</h4>
        <ul class="request-log" data-testid="request-log">
          <li v-for="(entry, index) in requestLog" :key="index">
            {{ entry.method }} {{ entry.path }} → {{ entry.status }}
          </li>
        </ul>

        <h4>导出文字</h4>
        <div class="export-pane" data-testid="export-text">
          <p v-for="(line, index) in exportLines" :key="index">{{ line }}</p>
        </div>

        <footer class="page-foot">
          <span>允许元素：{{ active.allowed_tags.join('、') }}</span>
          <span>外部请求：{{ active.external_requests.length }}</span>
        </footer>
      </section>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createClauseRegister,
  editRegisterParagraph,
  getClauseRegister,
  listClauseRegisters,
  migrateRegisterParagraph,
  previewClipboard,
  preserveRegisterParagraph,
  releaseClauseUndo,
  suspendClauseUndo,
  undoClausePaste,
} from '@/api/backend-service'
import type {
  ClauseRegister,
  ClauseRegisterSummary,
  PastePreview,
  RegisterParagraph,
  RegisterReceipt,
} from '@/api/backend-service'

const registers = ref<ClauseRegisterSummary[]>([])
const total = ref(0)
const errorMessage = ref('')
const conflictMessage = ref('')
const actor = ref('甲')
const active = ref<ClauseRegister | null>(null)

const showCreate = ref(false)
const creating = ref(false)
const draftTitle = ref('')
const draftOwner = ref('甲')
const clipboardHtml = ref('')
const clipboardPlain = ref('')
const preview = ref<PastePreview | null>(null)
const allowedTags = ref<string[]>(['p', 'strong', 'em'])

const editingPid = ref<string | null>(null)
const editHtml = ref('')
const editPlain = ref('')
const editMode = ref<'inline' | 'paste'>('inline')

const requestLog = ref<{ method: string; path: string; status: number }[]>([])

const SAMPLE_HTML = [
  '<p>第一条：<strong>付款期限为验收后三十日</strong>，逾期须书面说明。</p>',
  '<p>第二条：争议由合同签订地法院管辖，双方先行协商。</p>',
  '<span data-demo="无害未知">粘贴来源备注</span>',
].join('')
const SAMPLE_PLAIN = [
  '第一条：付款期限为验收后三十日，逾期须书面说明。',
  '第二条：争议由合同签订地法院管辖，双方先行协商。',
].join('\n\n')

const myUndoCount = computed(() =>
  registers.value.filter((row) => row['登记人'] === actor.value).length)
const myClaimCount = computed(() => {
  if (!active.value) return 0
  return active.value.paragraphs.filter(
    (paragraph) => paragraph.claim?.actor === actor.value && paragraph.origin !== '迁入原件'
      && !paragraph.claim?.standalone,
  ).length
})

const myTodos = computed(() => {
  if (!active.value) return []
  const todos: { key: string; text: string }[] = []
  for (const receipt of active.value.receipts) {
    if (receipt.state === 'pending' && receipt.actor === actor.value) {
      todos.push({
        key: `undo-${receipt.id}`,
        text: `你是${receipt.actor}：可撤销整次粘贴（${receipt.id}），未改动的段落会回退。`,
      })
      if (receipt.held_pids.length) {
        todos.push({
          key: `split-${receipt.id}`,
          text: '粘贴中有段落被他人签署保全：直接撤销只会回退其余段落，已签内容仍会保留。',
        })
      }
    }
    if (receipt.state === 'suspended' && receipt.actor === actor.value) {
      todos.push({
        key: `release-${receipt.id}`,
        text: '整段撤销已挂起：待对方把已签修订迁入自己的原件后再释放。',
      })
    }
  }
  for (const paragraph of active.value.paragraphs) {
    if (paragraph.claim?.actor === actor.value && !paragraph.claim.standalone) {
      todos.push({
        key: `migrate-${paragraph.pid}`,
        text: `你有${paragraph.pid}的签署保全：需把它迁入自己的原件后才能释放整段撤销。`,
      })
    }
  }
  return todos
})

const exportLines = computed(() => {
  if (!active.value) return []
  return active.value.plain.split('\n\n').filter(Boolean)
})

function log(method: string, path: string, status: number) {
  requestLog.value.push({ method, path, status })
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listClauseRegisters()
    registers.value = payload.items
    total.value = payload.total
    if (active.value) {
      const fresh = await getClauseRegister(active.value.id)
      active.value = fresh
      allowedTags.value = fresh.allowed_tags
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '条款列表读取失败'
  }
}

function openCreate() {
  showCreate.value = true
  draftTitle.value = ''
  draftOwner.value = actor.value
  clipboardHtml.value = SAMPLE_HTML
  clipboardPlain.value = SAMPLE_PLAIN
  void runPreview()
}

function loadSample() {
  clipboardHtml.value = SAMPLE_HTML
  clipboardPlain.value = SAMPLE_PLAIN
  void runPreview()
}

let previewTimer: number | undefined
function schedulePreview() {
  window.clearTimeout(previewTimer)
  previewTimer = window.setTimeout(() => void runPreview(), 250)
}

async function runPreview() {
  try {
    const result = await previewClipboard(clipboardHtml.value || null, clipboardPlain.value || null)
    preview.value = result
    allowedTags.value = result.allowed_tags
    log('POST', '/api/clause-register/preview', 200)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '预览失败'
  }
}

function onClipboardPaste(event: ClipboardEvent, target: 'create' | 'edit') {
  const data = event.clipboardData
  if (!data) return
  const html = data.getData('text/html')
  const plain = data.getData('text/plain')
  if (target === 'create') {
    clipboardHtml.value = html
    clipboardPlain.value = plain
    void runPreview()
    return
  }
  editMode.value = 'paste'
  editHtml.value = html
  editPlain.value = plain
}

async function submitCreate() {
  if (!preview.value) await runPreview()
  creating.value = true
  errorMessage.value = ''
  try {
    const created = await createClauseRegister({
      title: draftTitle.value,
      owner: draftOwner.value,
      html: clipboardHtml.value || null,
      plain: clipboardPlain.value || null,
    })
    log('POST', '/api/clause-register/registers', 201)
    showCreate.value = false
    actor.value = draftOwner.value || actor.value
    await reload()
    active.value = created
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function openRegister(id: number) {
  conflictMessage.value = ''
  try {
    active.value = await getClauseRegister(id)
    log('GET', `/api/clause-register/${id}`, 200)
    allowedTags.value = active.value.allowed_tags
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '条款读取失败'
  }
}

function startEdit(paragraph: RegisterParagraph) {
  editingPid.value = paragraph.pid
  editMode.value = 'inline'
  editHtml.value = paragraph.html
  editPlain.value = paragraph.text
}

function startPasteReplace(paragraph: RegisterParagraph) {
  editingPid.value = paragraph.pid
  editMode.value = 'paste'
  editHtml.value = `<p>${paragraph.html.replace(/^<p>|<\/p>$/g, '')}</p>`
  editPlain.value = paragraph.text
}

async function saveEdit(paragraph: RegisterParagraph) {
  if (!active.value) return
  conflictMessage.value = ''
  try {
    active.value = await editRegisterParagraph(active.value.id, paragraph.pid, {
      actor: actor.value,
      html: editHtml.value,
      plain: editMode.value === 'paste' ? editPlain.value : null,
      base_version: active.value.version,
    })
    log('PATCH', `/api/clause-register/${active.value.id}/paragraphs/${paragraph.pid}`, 200)
    editingPid.value = null
    await reload()
  } catch (error) {
    conflictMessage.value = error instanceof Error ? error.message : '保存失败'
  }
}

async function preserve(pid: string) {
  if (!active.value) return
  conflictMessage.value = ''
  try {
    active.value = await preserveRegisterParagraph(active.value.id, pid, {
      actor: actor.value, base_version: active.value.version,
    })
    log('POST', `/api/clause-register/${active.value.id}/paragraphs/${pid}/preserve`, 200)
    await reload()
  } catch (error) {
    conflictMessage.value = error instanceof Error ? error.message : '签署保全失败'
  }
}

async function migrate(pid: string) {
  if (!active.value) return
  conflictMessage.value = ''
  try {
    active.value = await migrateRegisterParagraph(active.value.id, pid, {
      actor: actor.value, base_version: active.value.version,
    })
    log('POST', `/api/clause-register/${active.value.id}/paragraphs/${pid}/migrate`, 200)
    await reload()
  } catch (error) {
    conflictMessage.value = error instanceof Error ? error.message : '迁入失败'
  }
}

async function undo(receiptId: string) {
  if (!active.value) return
  conflictMessage.value = ''
  try {
    active.value = await undoClausePaste(active.value.id, receiptId, {
      actor: actor.value, base_version: active.value.version,
    })
    log('POST', `/api/clause-register/${active.value.id}/receipts/${receiptId}/undo`, 200)
    await reload()
  } catch (error) {
    conflictMessage.value = error instanceof Error ? error.message : '撤销失败'
  }
}

async function suspend(receiptId: string) {
  if (!active.value) return
  conflictMessage.value = ''
  try {
    active.value = await suspendClauseUndo(active.value.id, receiptId, {
      actor: actor.value, base_version: active.value.version,
    })
    log('POST', `/api/clause-register/${active.value.id}/receipts/${receiptId}/suspend`, 200)
    await reload()
  } catch (error) {
    conflictMessage.value = error instanceof Error ? error.message : '挂起失败'
  }
}

async function release(receiptId: string) {
  if (!active.value) return
  conflictMessage.value = ''
  try {
    active.value = await releaseClauseUndo(active.value.id, receiptId, {
      actor: actor.value, base_version: active.value.version,
    })
    log('POST', `/api/clause-register/${active.value.id}/receipts/${receiptId}/release-undo`, 200)
    await reload()
  } catch (error) {
    conflictMessage.value = error instanceof Error ? error.message : '释放失败'
  }
}

onMounted(reload)
</script>
