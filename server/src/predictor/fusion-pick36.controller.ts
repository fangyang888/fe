import { Body, Controller, Get, Post } from '@nestjs/common';
import { HistoryService } from '../history/history.service';
import {
  FusionLedgerObservePayload,
  FusionPick36LedgerService,
  LedgerDraw,
} from './fusion-pick36-ledger.service';

@Controller('api/kill/fusion-pick36')
export class FusionPick36Controller {
  constructor(
    private readonly historyService: HistoryService,
    private readonly ledgerService: FusionPick36LedgerService,
  ) {}

  private async loadDraws(): Promise<LedgerDraw[]> {
    const raw = await this.historyService.findAll();
    return raw.map((r) => ({
      year: Number(r.year),
      No: Number(r.No),
      numbers: [r.n1, r.n2, r.n3, r.n4, r.n5, r.n6, r.n7].map(Number),
    }));
  }

  @Get('ledger')
  async getLedger() {
    return this.ledgerService.observe(await this.loadDraws());
  }

  @Post('ledger/observe')
  async observe(@Body() payload: FusionLedgerObservePayload) {
    return this.ledgerService.observe(await this.loadDraws(), payload);
  }
}
