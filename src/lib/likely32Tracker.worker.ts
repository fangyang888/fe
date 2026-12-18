import {buildLikely32Tracker} from './likely32Tracker';
self.onmessage = (event: MessageEvent<{history: unknown}>) => {
  try {self.postMessage({result: buildLikely32Tracker(event.data.history)});}
  catch (error) {self.postMessage({error: error instanceof Error ? error.message : '方案计算失败'});}
};
