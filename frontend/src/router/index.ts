import { createRouter, createWebHistory } from 'vue-router'

import ClauseRegisterView from '@/views/ClauseRegisterView.vue'
import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/clause_register', name: 'clause_register', component: ClauseRegisterView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
