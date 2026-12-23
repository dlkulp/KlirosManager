<template>
  <section class="col items-center">
    <div class="row justify-center text-center items-center q-mb-xs">
      <q-btn :disable="page <= 1" dense icon="chevron_left" flat @click="pageBack" class="q-mr-xs" />
      <q-input style="width: 2.5em" class="text-center" dense outlined v-model="page" />&nbsp/&nbsp{{ pages }}
      <q-btn :disable="page >= pages" dense icon="chevron_right" flat @click="pageNext" class="q-ml-xs" />
      <q-separator inset vertical class="q-ml-sm q-mr-sm" />
      <q-btn icon="remove" dense flat @click="zoomOut" />
      <q-btn icon="refresh" dense flat @click="zoomReset" />
      <q-btn icon="add" dense flat @click="zoomIn" />
    </div>
    <div class="row justify-center" :style="`${overflow.x} ${overflow.y} height: 100%;`">
      <VuePDF v-if="pdf" :page :scale :pdf @loaded="onLoaded"  />
    </div>
  </section>
</template>
<script lang="ts" setup>
import { VuePDF, usePDF } from '@tato30/vue-pdf'
import {PageViewport} from 'pdfjs-dist/types/src/display/page_viewport'
import { reactive, ref, watch } from 'vue';

export interface PdfViewer {
  src: string;
}
const props = defineProps<PdfViewer>();

const { pdf, pages } = usePDF({
  url: props.src,
  wasmUrl: "/wasm/",
  useWasm: true
});

const width = ref<number>(0);
const height = ref<number>(0);
const viewBox = ref<number[]>();
function onLoaded(viewPort: PageViewport) {
  console.log(viewPort)
  width.value = viewPort.width;
  height.value = viewPort.height;
  viewBox.value = viewPort.viewBox;
};

function pageBack() {
  if (page.value <= 1)
    page.value = 1;
  else page.value--;
}

function pageNext() {
  if (page.value >= pages.value)
    page.value = pages.value;
  else page.value++;
}

function zoomIn() {
  scale.value += .15;
}

function zoomOut() {
  scale.value -= .15;
}

function zoomReset() {
  scale.value = 1;
}

const overflow = reactive({x:"overflow-x: hidden", y:"overflow-y: hidden"});
watch([height, width], ([newHeight, newWidth]) => {
  if (viewBox.value) {
    if (newWidth > (viewBox.value[2] || 0))
      overflow.x = "overflow-x: scroll;";
    else
      overflow.x = "overflow-x: hidden;";

    if (newHeight > (viewBox.value[3] || 0))
      overflow.y = "overflow-y: scroll;";
    else
      overflow.y = "overflow-y: hidden;";
  }
})

const page = ref<number>(1);
watch(page, (newVal, oldVal) => {
  if (newVal >= pages.value)
    page.value = pages.value;
  else if (newVal <= 1)
    page.value = 1;
});
const scale = ref<number>(1)
</script>
