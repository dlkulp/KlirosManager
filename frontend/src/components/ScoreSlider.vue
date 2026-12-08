<template>
  <div class="slideParent" v-if="scoreArr.length">
    <div class="leftArrow text-center" @click="scroll(-1)" style="display:none">
      <q-icon color="white" name="chevron_left" />
    </div>
    <div class="rightArrow text-center" @click="scroll(1)">
      <q-icon color="white" name="chevron_right" />
    </div>
    <div class="slider no-wrap justify-left items-start content-start">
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
<style lang="scss">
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
import { ref } from 'vue';
import { inRange } from '@/helpers/helpers';

export interface ScoreSliderProps {
  scoreArr: ResourceWithMetadataDto[];
}

const scrollPos = ref<number>(0);

async function scroll(dir: -1 | 1) {
  let s = document.querySelector(".slider") as HTMLElement;
  let l = document.querySelector(".leftArrow") as HTMLElement;
  let r = document.querySelector(".rightArrow") as HTMLElement;
  if (s) {
    scrollPos.value += (300 * dir);
    await s.scrollTo({
      left: scrollPos.value,
      behavior: "smooth"
    });

    if (s && s.scrollLeft == 0)
      l.style.display = "none";
    else l.style.display = "unset";

    // Scrolling doesn't take you to the full width, it shows you the left most pixel of the viewport
    // This seems to be imprecise, so using inRange ensures we hide the button when we're "close enough"
    let width = s.scrollWidth - s.offsetWidth;
    if (s && inRange(s.scrollLeft, width+3, width-3))
      r.style.display = "none";
    else r.style.display = "unset";
  }
}

defineProps<ScoreSliderProps>();
</script>
