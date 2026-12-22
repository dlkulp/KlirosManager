<template>
  <div v-if="!empty" :class="`all-works fit row wrap justify-${justify} items-start content-start`">
    <template v-for="(score, index) in scoreArr"
      :key="`${score.title}-${index}`">
        <score-preview :large="largeItems" :score="score"/>
    </template>
  </div>
  <div v-else :class="`all-works fit row wrap justify-${justify} items-start content-start`">
    <score-preview :large="largeItems" skeleton />
    <score-preview :large="largeItems" skeleton />
    <score-preview :large="largeItems" skeleton />
  </div>
</template>

<script setup lang="ts">
import { ResourceWithMetadataDto } from '@/types/api-client';
import ScorePreview from "@/components/ScorePreview.vue";
import { computed, onMounted } from 'vue';

export interface ScoreGridProps {
  scoreArr: ResourceWithMetadataDto[];
  justify?: string;
  largeItems?: boolean;
  skeleton?: boolean;
}

const props = withDefaults(defineProps<ScoreGridProps>(), {
  justify: "start",
  largeItems: false,
  skeleton: false
});

let empty = computed(() => {
  if (props.skeleton || props.scoreArr.length == 0)
    return true;
  else return false;
})
</script>
