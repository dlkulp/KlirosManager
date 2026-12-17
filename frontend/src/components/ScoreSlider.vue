<template>
  <div class="slideParent" v-if="scoreArr.length">
    <div class="leftArrow text-center" @click="scroll(-1)" ref="l" style="display:none">
      <q-icon color="white" name="chevron_left" />
    </div>
    <div class="rightArrow text-center" @click="scroll(1)" ref="r">
      <q-icon color="white" name="chevron_right" />
    </div>
    <div class="slider no-wrap justify-left items-start content-start" ref="s">
      <template v-for="(score, index) in scoreArr"
        :key="`${score.title}-${index}`"
        :to="score.detail_url">
          <score-preview :score="score"/>
      </template>
    </div>
  </div>
  <div v-else>
    No scores here.
  </div>
</template>
<style scoped lang="scss">
.slideParent {
  width:100%;
  overflow:hidden;
}
.slider {
  overflow: hidden;
  width: 100%;
  position: relative;
  white-space: nowrap;
}
.rightArrow, .leftArrow {
  cursor: pointer;
  width: 10%;
  position: absolute;
  height: 445px;
  z-index: 2;
  font-size: 6em;
  display: unset;
  justify-content: center;
  align-items: center;
  text-align:center;
}
.rightArrow:hover, .leftArrow:hover {
  font-size: 7em;
}
.rightArrow i, .leftArrow i {
  transform: translateY(-50%);
  top: 50%;
}
.rightArrow {
  right: 0;
  background-image: linear-gradient(to right, rgba(0,0,0,0), rgba(0, 0, 0, .75))
}
.leftArrow {
  left: 0;
  background-image: linear-gradient(to left, rgba(0,0,0,0), rgba(0, 0, 0, .75))
}
</style>
<script setup lang="ts">
import { ResourceWithMetadataDto } from '@/types/api-client';
import ScorePreview from "@/components/ScorePreview.vue";
import { onMounted, ref, watch } from 'vue';
import { inRange } from '@/helpers/helpers';

const s = ref<HTMLElement>();
const l = ref<HTMLElement>();
const r = ref<HTMLElement>();

export interface ScoreSliderProps {
  scoreArr: ResourceWithMetadataDto[];
}

const scrollPos = ref<number>(0);

async function scroll(dir: -1 | 1) {
  if (s.value && l.value && r.value) {
    scrollPos.value += (300 * dir);
    await s.value.scrollTo({
      left: scrollPos.value,
      behavior: "smooth"
    });

    if (s && s.value.scrollLeft == 0)
      l.value.style.display = "none";
    else l.value.style.display = "unset";

    // Scrolling doesn't take you to the full width, it shows you the left most pixel of the viewport
    // This seems to be imprecise, so using inRange ensures we hide the button when we're "close enough"
    let width = s.value.scrollWidth - s.value.offsetWidth;
    if (s && inRange(s.value.scrollLeft, width+3, width-3))
      r.value.style.display = "none";
    else r.value.style.display = "unset";
  }
}

watch([s, l, r], (newVals, oldVals) => {
  if (s.value && l.value && r.value)
    if (props.scoreArr.length * 274 < s.value.offsetWidth) {
      l.value.style.display = "none";
      r.value.style.display = "none";
    }
})

const props = defineProps<ScoreSliderProps>();
</script>
