import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import DowntimeBookingView from '@/views/DowntimeBookingView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/downtime_booking', name: 'downtime_booking', component: DowntimeBookingView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
