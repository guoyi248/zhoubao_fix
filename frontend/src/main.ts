/**
 * 应用入口：按需注册 Element Plus 组件 + Pinia + Vue Router。
 */
import { createApp } from "vue";
import { createPinia } from "pinia";
import {
  ElAlert,
  ElButton,
  ElConfigProvider,
  ElDatePicker,
  ElDescriptions,
  ElDescriptionsItem,
  ElDialog,
  ElDrawer,
  ElDropdown,
  ElDropdownItem,
  ElDropdownMenu,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElLoading,
  ElOption,
  ElPagination,
  ElRadio,
  ElSelect,
  ElSwitch,
  ElTag,
  ElUpload,
} from "element-plus";
import { autoAnimatePlugin } from "@formkit/auto-animate/vue";
import "element-plus/dist/index.css";
import "./style.css";
import App from "./App.vue";
import router from "./router";

const app = createApp(App);
app.use(createPinia());
app.use(router);
app.use(ElLoading);
app.use(autoAnimatePlugin, { duration: 170, easing: "ease-out" });

const components = [
  ElAlert,
  ElButton,
  ElConfigProvider,
  ElDatePicker,
  ElDescriptions,
  ElDescriptionsItem,
  ElDialog,
  ElDrawer,
  ElDropdown,
  ElDropdownItem,
  ElDropdownMenu,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElOption,
  ElPagination,
  ElRadio,
  ElSelect,
  ElSwitch,
  ElTag,
  ElUpload,
];
for (const comp of components) {
  if (comp.name) app.component(comp.name, comp);
}

void router.isReady().then(() => app.mount("#app"));
