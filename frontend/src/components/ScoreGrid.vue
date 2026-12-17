<template>
  <div :class="`all-works fit row wrap justify-${justify} items-start content-start`">
    <template v-for="(score, index) in scoreArr"
      :key="`${score.title}-${index}`">
        <score-preview :large="largeItems" :score="score"/>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ResourceWithMetadataDto } from '@/types/api-client';
import ScorePreview from "@/components/ScorePreview.vue";

export interface ScoreGridProps {
  scoreArr: ResourceWithMetadataDto[];
  justify?: string;
  largeItems?: boolean;
}

withDefaults(defineProps<ScoreGridProps>(), {
  justify: "start",
  largeItems: false
});
</script>
